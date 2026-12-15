from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from itertools import combinations
from collections import defaultdict
import os

from backend.db import (
    get_db,
    get_fixtures,
    get_historical_matches
)
from backend.model import (
    predict_fixture,
    MODEL_VERSION
)

LUANDA = ZoneInfo("Africa/Luanda")

MIN_ODDS = float(os.getenv("MIN_ACCUMULATOR_ODDS", "1.40"))
MAX_ODDS = float(os.getenv("MAX_ACCUMULATOR_ODDS", "1.55"))
MAX_LEGS = int(os.getenv("MAX_SELECTIONS", "3"))
MIN_PROBABILITY = float(
    os.getenv("MIN_INDIVIDUAL_PROBABILITY", "0.62")
)

# Provisional uncertainty adjustment. This is not a
# measured correlation coefficient.
CROSS_MATCH_HAIRCUT = 0.97


def local_now():
    return datetime.now(LUANDA)


def parse_datetime(value):
    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LUANDA)

    return parsed.astimezone(LUANDA)


def get_fixture_odds(fixture_id):
    with get_db() as db:
        rows = db.execute("""
            SELECT *
            FROM odds
            WHERE fixture_id = ?
            ORDER BY captured_at DESC
        """, (fixture_id,)).fetchall()

    # Prefer PremierBet when available. Otherwise use
    # the best available manually/provider-entered price.
    grouped = defaultdict(list)

    for row in rows:
        item = dict(row)
        key = (item["market"], item["selection"])
        grouped[key].append(item)

    selected = []

    for entries in grouped.values():
        premierbet = [
            item for item in entries
            if "premierbet" in item["bookmaker"].lower()
        ]

        pool = premierbet if premierbet else entries

        selected.append(
            max(pool, key=lambda item: item["decimal_odds"])
        )

    return selected


def build_candidates():
    now = local_now()
    fixtures = get_fixtures()
    historical = get_historical_matches()

    candidates = []

    for fixture in fixtures:
        try:
            kickoff = parse_datetime(fixture["kickoff"])
        except (ValueError, TypeError):
            continue

        if kickoff <= now:
            continue

        # Never use matches dated on or after the fixture date.
        fixture_date = kickoff.date().isoformat()

        past_matches = [
            match for match in historical
            if match["match_date"][:10] < fixture_date
        ]

        if len(past_matches) < 10:
            continue

        try:
            prediction = predict_fixture(
                fixture["home_team"],
                fixture["away_team"],
                past_matches
            )
        except (ValueError, KeyError, TypeError):
            continue

        odds_rows = get_fixture_odds(fixture["id"])

        for odd in odds_rows:
            market = odd["market"].upper().strip()
            selection = odd["selection"].strip()

            market_predictions = prediction["markets"].get(
                market
            )

            if not market_predictions:
                continue

            probability = market_predictions.get(selection)

            if probability is None:
                continue

            probability = float(probability)
            decimal_odds = float(odd["decimal_odds"])

            if not 0 < probability < 1:
                continue

            if decimal_odds <= 1:
                continue

            if probability < MIN_PROBABILITY:
                continue

            # An individual selection must have positive
            # estimated expected value before combination.
            if probability * decimal_odds <= 1:
                continue

            candidates.append({
                "fixture_id": fixture["id"],
                "home_team": fixture["home_team"],
                "away_team": fixture["away_team"],
                "competition": fixture["competition"],
                "kickoff": fixture["kickoff"],
                "market": market,
                "selection": selection,
                "odds": decimal_odds,
                "probability": probability,
                "bookmaker": odd["bookmaker"]
            })

    return candidates


def build_accumulators(candidates):
    possible = []

    for size in range(1, MAX_LEGS + 1):
        for legs in combinations(candidates, size):

            fixture_ids = [
                leg["fixture_id"] for leg in legs
            ]

            # Only one selection per match.
            if len(set(fixture_ids)) != len(fixture_ids):
                continue

            total_odds = 1.0

            for leg in legs:
                total_odds *= leg["odds"]

            if not MIN_ODDS <= total_odds <= MAX_ODDS:
                continue

            # Basic independence calculation with a
            # conservative uncertainty haircut.
            joint_probability = 1.0

            for leg in legs:
                joint_probability *= leg["probability"]

            joint_probability *= (
                CROSS_MATCH_HAIRCUT ** (size - 1)
            )

            joint_probability = min(
                0.999,
                max(0.0, joint_probability)
            )

            expected_value = (
                joint_probability * total_odds
            ) - 1

            if expected_value <= 0:
                continue

            possible.append({
                "legs": list(legs),
                "total_odds": total_odds,
                "probability": joint_probability,
                "expected_value": expected_value
            })

    # Rank by estimated expected value.
    possible.sort(
        key=lambda item: item["expected_value"],
        reverse=True
    )

    return possible


def save_recommendation(result, recommendation_date):
    with get_db() as db:

        existing = db.execute("""
            SELECT id
            FROM recommendations
            WHERE recommendation_date = ?
        """, (recommendation_date,)).fetchone()

        if existing:
            return {
                "created": False,
                "message": "A recommendation already exists for this date.",
                "recommendation_id": existing["id"]
            }

        if result is None:
            cursor = db.execute("""
                INSERT INTO recommendations (
                    recommendation_date,
                    status,
                    model_version,
                    explanation
                )
                VALUES (?, 'no_recommendation', ?, ?)
            """, (
                recommendation_date,
                MODEL_VERSION,
                "No accumulator satisfied all selection criteria."
            ))

            return {
                "created": True,
                "status": "no_recommendation",
                "recommendation_id": cursor.lastrowid
            }

        cursor = db.execute("""
            INSERT INTO recommendations (
                recommendation_date,
                status,
                total_odds,
                estimated_probability,
                expected_value,
                model_version,
                explanation
            )
            VALUES (?, 'pending', ?, ?, ?, ?, ?)
        """, (
            recommendation_date,
            result["total_odds"],
            result["probability"],
            result["expected_value"],
            MODEL_VERSION,
            (
                "Generated using the baseline Poisson model. "
                "Cross-match dependence is not yet empirically calibrated."
            )
        ))

        recommendation_id = cursor.lastrowid

        for leg in result["legs"]:
            db.execute("""
                INSERT INTO recommendation_legs (
                    recommendation_id,
                    fixture_id,
                    market,
                    selection,
                    decimal_odds,
                    estimated_probability
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                recommendation_id,
                leg["fixture_id"],
                leg["market"],
                leg["selection"],
                leg["odds"],
                leg["probability"]
            ))

        return {
            "created": True,
            "status": "pending",
            "recommendation_id": recommendation_id,
            "total_odds": round(result["total_odds"], 3),
            "estimated_probability": round(
                result["probability"], 4
            ),
            "expected_value": round(
                result["expected_value"], 4
            ),
            "legs": result["legs"]
        }


def generate_daily_recommendation():
    today = local_now().date().isoformat()

    with get_db() as db:
        existing = db.execute("""
            SELECT id, status
            FROM recommendations
            WHERE recommendation_date = ?
        """, (today,)).fetchone()

    if existing:
        return {
            "created": False,
            "status": existing["status"],
            "recommendation_id": existing["id"],
            "message": "Today's recommendation was already processed."
        }

    candidates = build_candidates()
    accumulators = build_accumulators(candidates)

    best = accumulators[0] if accumulators else None

    return save_recommendation(best, today)

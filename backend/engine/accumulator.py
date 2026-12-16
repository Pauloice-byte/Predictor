
from itertools import combinations
from datetime import datetime, timezone

from backend.config import (
    MIN_ACCUMULATOR_ODDS,
    MAX_ACCUMULATOR_ODDS,
    MIN_LEGS,
    MAX_LEGS,
    MIN_LEG_PROBABILITY,
    MIN_EXPECTED_VALUE,
    PREFERRED_BOOKMAKER,
)
from backend.engine.poisson import analyse_fixture
from backend.models import Odds


MAX_ODDS_AGE_HOURS = 24
MAX_CANDIDATES = 80


def normalise_name(value: str):
    return "".join(
        char.lower()
        for char in (value or "")
        if char.isalnum()
    )


def odds_are_fresh(odd: Odds):
    captured = odd.captured_at

    if captured is None:
        return False

    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)

    age_hours = (
        datetime.now(timezone.utc) - captured
    ).total_seconds() / 3600

    return 0 <= age_hours <= MAX_ODDS_AGE_HOURS


def build_candidates(db, fixtures):
    candidates = []
    preferred = normalise_name(PREFERRED_BOOKMAKER)

    for fixture in fixtures:
        analysis = analyse_fixture(db, fixture)

        if not analysis.get("available"):
            continue

        odds_rows = (
            db.query(Odds)
            .filter(Odds.fixture_id == fixture.id)
            .all()
        )

        for odd in odds_rows:
            if normalise_name(odd.bookmaker) != preferred:
                continue

            if not odds_are_fresh(odd):
                continue

            if odd.decimal_odds <= 1:
                continue

            probabilities = analysis["probabilities"].get(
                odd.market.upper()
            )

            if not probabilities:
                continue

            probability = probabilities.get(odd.selection)

            if probability is None:
                continue

            if not MIN_LEG_PROBABILITY <= probability <= 1:
                continue

            value = probability * odd.decimal_odds - 1.0

            if value <= 0:
                continue

            candidates.append({
                "fixture_id": fixture.id,
                "home_team": fixture.home_team,
                "away_team": fixture.away_team,
                "league": fixture.league_name,
                "kickoff": fixture.kickoff,
                "market": odd.market.upper(),
                "selection": odd.selection,
                "odds": float(odd.decimal_odds),
                "probability": float(probability),
                "single_expected_value": value,
                "bookmaker": odd.bookmaker,
                "odds_source": odd.source,
                "model_version": analysis["model_version"],
            })

    candidates.sort(
        key=lambda item: item["single_expected_value"],
        reverse=True,
    )

    return candidates[:MAX_CANDIDATES]


def valid_combination(legs):
    fixture_ids = [leg["fixture_id"] for leg in legs]

    if len(fixture_ids) != len(set(fixture_ids)):
        return False

    teams = set()

    for leg in legs:
        for team in (
            normalise_name(leg["home_team"]),
            normalise_name(leg["away_team"]),
        ):
            if team in teams:
                return False
            teams.add(team)

    return True


def choose_accumulator(candidates):
    if not candidates:
        return None

    best = None
    max_legs = min(MAX_LEGS, len(candidates))

    for count in range(max(MIN_LEGS, 1), max_legs + 1):
        for combination in combinations(candidates, count):
            legs = list(combination)

            if not valid_combination(legs):
                continue

            total_odds = 1.0
            probability = 1.0

            for leg in legs:
                total_odds *= leg["odds"]
                probability *= leg["probability"]

            if not (
                MIN_ACCUMULATOR_ODDS
                <= total_odds
                <= MAX_ACCUMULATOR_ODDS
            ):
                continue

            expected_value = probability * total_odds - 1.0

            if expected_value < MIN_EXPECTED_VALUE:
                continue

            candidate = {
                "legs": legs,
                "total_odds": total_odds,
                "estimated_probability": probability,
                "expected_value": expected_value,
                "bookmaker": legs[0]["bookmaker"],
            }

            if (
                best is None
                or candidate["expected_value"] > best["expected_value"]
            ):
                best = candidate

    return best

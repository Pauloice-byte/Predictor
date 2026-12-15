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


MAX_ODDS_AGE_HOURS = 36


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

            market = odd.market.upper()
            selection = odd.selection

            market_probabilities = analysis[
                "probabilities"
            ].get(market)

            if not market_probabilities:
                continue

            probability = market_probabilities.get(selection)

            if probability is None:
                continue

            if probability < MIN_LEG_PROBABILITY:
                continue

            if odd.decimal_odds <= 1:
                continue

            single_expected_value = (
                probability * odd.decimal_odds
            ) - 1.0

            if single_expected_value <= 0:
                continue

            candidates.append({
                "fixture_id": fixture.id,
                "home_team": fixture.home_team,
                "away_team": fixture.away_team,
                "league": fixture.league_name,
                "kickoff": fixture.kickoff,
                "market": market,
                "selection": selection,
                "odds": odd.decimal_odds,
                "probability": probability,
                "single_expected_value": single_expected_value,
                "bookmaker": odd.bookmaker,
            })

    return candidates


def valid_combination(legs):
    fixture_ids = [leg["fixture_id"] for leg in legs]

    if len(fixture_ids) != len(set(fixture_ids)):
        return False

    teams = set()

    for leg in legs:
        for team in (leg["home_team"], leg["away_team"]):
            if team in teams:
                return False
            teams.add(team)

    return True


def choose_accumulator(candidates):
    if not candidates:
        return None

    best = None

    upper_legs = min(MAX_LEGS, len(candidates))

    for number_of_legs in range(MIN_LEGS, upper_legs + 1):
        for combination in combinations(
            candidates,
            number_of_legs,
        ):
            legs = list(combination)

            if not valid_combination(legs):
                continue

            total_odds = 1.0
            estimated_probability = 1.0

            for leg in legs:
                total_odds *= leg["odds"]
                estimated_probability *= leg["probability"]

            if not (
                MIN_ACCUMULATOR_ODDS
                <= total_odds
                <= MAX_ACCUMULATOR_ODDS
            ):
                continue

            expected_value = (
                estimated_probability * total_odds
            ) - 1.0

            if expected_value < MIN_EXPECTED_VALUE:
                continue

            candidate = {
                "legs": legs,
                "total_odds": total_odds,
                "estimated_probability": estimated_probability,
                "expected_value": expected_value,
                "bookmaker": legs[0]["bookmaker"],
            }

            if (
                best is None
                or candidate["expected_value"]
                > best["expected_value"]
            ):
                best = candidate

    return best

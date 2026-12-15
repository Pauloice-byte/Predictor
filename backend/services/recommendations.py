from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from backend.config import APP_TIMEZONE
from backend.engine.accumulator import (
    build_candidates,
    choose_accumulator,
)
from backend.engine.poisson import MODEL_VERSION
from backend.models import (
    DailyRun,
    Fixture,
    Recommendation,
    RecommendationLeg,
)


def local_date():
    return datetime.now(
        ZoneInfo(APP_TIMEZONE)
    ).date().isoformat()


def generate_daily_recommendation(db: Session):
    today = local_date()

    existing = (
        db.query(Recommendation)
        .filter(
            Recommendation.recommendation_date == today
        )
        .first()
    )

    if existing is not None:
        return existing

    now_utc = datetime.now(timezone.utc)

    fixtures = (
        db.query(Fixture)
        .filter(Fixture.status == "scheduled")
        .all()
    )

    future_fixtures = []

    for fixture in fixtures:
        try:
            kickoff = datetime.fromisoformat(
                fixture.kickoff.replace("Z", "+00:00")
            )

            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(
                    tzinfo=timezone.utc
                )

            if kickoff > now_utc:
                future_fixtures.append(fixture)

        except ValueError:
            continue

    candidates = build_candidates(
        db,
        future_fixtures
    )

    accumulator = choose_accumulator(candidates)

    if accumulator is None:
        recommendation = Recommendation(
            recommendation_date=today,
            status="no_pick",
            total_odds=None,
            estimated_probability=None,
            expected_value=None,
            model_version=MODEL_VERSION,
            bookmaker=None,
            note=(
                "No qualifying accumulator. "
                "The available data did not produce a combination "
                "meeting all probability, value and odds requirements."
            ),
        )

        db.add(recommendation)
        db.commit()
        db.refresh(recommendation)

        return recommendation

    recommendation = Recommendation(
        recommendation_date=today,
        status="pending",
        total_odds=accumulator["total_odds"],
        estimated_probability=accumulator[
            "estimated_probability"
        ],
        expected_value=accumulator["expected_value"],
        model_version=MODEL_VERSION,
        bookmaker=accumulator["bookmaker"],
        note=(
            "Generated from available historical results and "
            "stored bookmaker odds. Probabilities are model estimates."
        ),
    )

    db.add(recommendation)
    db.flush()

    for leg in accumulator["legs"]:
        db.add(
            RecommendationLeg(
                recommendation_id=recommendation.id,
                fixture_id=leg["fixture_id"],
                market=leg["market"],
                selection=leg["selection"],
                odds=leg["odds"],
                probability=leg["probability"],
                result="pending",
            )
        )

    db.commit()
    db.refresh(recommendation)

    return recommendation


def settle_selection(
    market: str,
    selection: str,
    home_goals: int,
    away_goals: int,
):
    market = market.upper()

    if market == "1X2":
        outcome = (
            "Home" if home_goals > away_goals
            else "Away" if away_goals > home_goals
            else "Draw"
        )
        return "won" if selection == outcome else "lost"

    if market == "DOUBLE_CHANCE":
        if selection == "1X":
            won = home_goals >= away_goals
        elif selection == "X2":
            won = away_goals >= home_goals
        elif selection == "12":
            won = home_goals != away_goals
        else:
            return "void"

        return "won" if won else "lost"

    if market == "BTTS":
        both_scored = home_goals > 0 and away_goals > 0

        if selection == "Yes":
            won = both_scored
        elif selection == "No":
            won = not both_scored
        else:
            return "void"

        return "won" if won else "lost"

    if market == "TOTAL_GOALS":
        parts = selection.split()

        if len(parts) != 2:
            return "void"

        direction = parts[0].lower()

        try:
            line = float(parts[1])
        except ValueError:
            return "void"

        total = home_goals + away_goals

        if direction == "over":
            won = total > line
        elif direction == "under":
            won = total < line
        else:
            return "void"

        return "won" if won else "lost"

    return "void"


def settle_fixture(
    db: Session,
    fixture: Fixture,
    home_goals: int,
    away_goals: int,
):
    fixture.home_goals = home_goals
    fixture.away_goals = away_goals
    fixture.status = "finished"

    settled_count = 0

    for leg in fixture.recommendation_legs:
        if leg.result != "pending":
            continue

        leg.result = settle_selection(
            leg.market,
            leg.selection,
            home_goals,
            away_goals,
        )

        settled_count += 1

        recommendation = leg.recommendation

        results = [
            item.result
            for item in recommendation.legs
        ]

        if "lost" in results:
            recommendation.status = "lost"
        elif results and all(
            result in {"won", "void"}
            for result in results
        ):
            recommendation.status = "won"
        else:
            recommendation.status = "pending"

        if recommendation.status in {"won", "lost"}:
            recommendation.settled_at = datetime.now(
                timezone.utc
            )

    db.commit()

    return {
        "fixture_id": fixture.id,
        "score": f"{home_goals}-{away_goals}",
        "settled_legs": settled_count,
      }

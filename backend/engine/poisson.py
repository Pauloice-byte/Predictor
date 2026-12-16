
import math

from sqlalchemy.orm import Session

from backend.models import Fixture
from backend.services.timesfm_client import (
    TimesFMError,
    forecast_goal_sequences,
)


MODEL_VERSION = "timesfm-2.5-poisson-blend-1.0"
MAX_GOALS = 10
MIN_LEAGUE_MATCHES = 20
MIN_TEAM_MATCHES = 8
PRIOR_MATCHES = 5.0
TIMESFM_WEIGHT = 0.40


def poisson_probability(goals: int, expected_goals: float) -> float:
    if expected_goals <= 0:
        return 1.0 if goals == 0 else 0.0

    return (
        math.exp(-expected_goals)
        * expected_goals ** goals
        / math.factorial(goals)
    )


def goal_matrix(home_lambda: float, away_lambda: float):
    home_distribution = [
        poisson_probability(i, home_lambda)
        for i in range(MAX_GOALS + 1)
    ]
    away_distribution = [
        poisson_probability(i, away_lambda)
        for i in range(MAX_GOALS + 1)
    ]

    return [
        [
            home_distribution[h] * away_distribution[a]
            for a in range(MAX_GOALS + 1)
        ]
        for h in range(MAX_GOALS + 1)
    ]


def calculate_market_probabilities(matrix):
    home_win = draw = away_win = 0.0
    over_15 = over_25 = over_35 = 0.0
    btts_yes = 0.0

    for home_goals, row in enumerate(matrix):
        for away_goals, probability in enumerate(row):
            if home_goals > away_goals:
                home_win += probability
            elif home_goals == away_goals:
                draw += probability
            else:
                away_win += probability

            total = home_goals + away_goals

            if total >= 2:
                over_15 += probability
            if total >= 3:
                over_25 += probability
            if total >= 4:
                over_35 += probability
            if home_goals > 0 and away_goals > 0:
                btts_yes += probability

    total_1x2 = home_win + draw + away_win

    if total_1x2:
        home_win /= total_1x2
        draw /= total_1x2
        away_win /= total_1x2

    return {
        "1X2": {
            "Home": home_win,
            "Draw": draw,
            "Away": away_win,
        },
        "DOUBLE_CHANCE": {
            "1X": home_win + draw,
            "X2": draw + away_win,
            "12": home_win + away_win,
        },
        "TOTAL_GOALS": {
            "Over 1.5": over_15,
            "Under 1.5": 1.0 - over_15,
            "Over 2.5": over_25,
            "Under 2.5": 1.0 - over_25,
            "Over 3.5": over_35,
            "Under 3.5": 1.0 - over_35,
        },
        "BTTS": {
            "Yes": btts_yes,
            "No": 1.0 - btts_yes,
        },
    }


def weighted_average(values, prior):
    if not values:
        return prior

    return (
        sum(values) + prior * PRIOR_MATCHES
    ) / (
        len(values) + PRIOR_MATCHES
    )


def estimate_expected_goals(db: Session, fixture: Fixture):
    matches = (
        db.query(Fixture)
        .filter(
            Fixture.league_id == fixture.league_id,
            Fixture.status == "finished",
            Fixture.home_goals.isnot(None),
            Fixture.away_goals.isnot(None),
            Fixture.kickoff < fixture.kickoff,
        )
        .order_by(Fixture.kickoff.desc())
        .limit(500)
        .all()
    )

    if len(matches) < MIN_LEAGUE_MATCHES:
        return None

    matches.reverse()

    league_home_avg = sum(m.home_goals for m in matches) / len(matches)
    league_away_avg = sum(m.away_goals for m in matches) / len(matches)

    if league_home_avg <= 0 or league_away_avg <= 0:
        return None

    home_scored = []
    home_conceded = []
    away_scored = []
    away_conceded = []

    for match in matches:
        if match.home_team == fixture.home_team:
            home_scored.append(float(match.home_goals))
            home_conceded.append(float(match.away_goals))

        if match.away_team == fixture.away_team:
            away_scored.append(float(match.away_goals))
            away_conceded.append(float(match.home_goals))

    if (
        len(home_scored) < MIN_TEAM_MATCHES
        or len(away_scored) < MIN_TEAM_MATCHES
    ):
        return None

    home_attack = weighted_average(
        home_scored, league_home_avg
    ) / league_home_avg

    away_defence = weighted_average(
        away_conceded, league_home_avg
    ) / league_home_avg

    away_attack = weighted_average(
        away_scored, league_away_avg
    ) / league_away_avg

    home_defence = weighted_average(
        home_conceded, league_away_avg
    ) / league_away_avg

    baseline_home = league_home_avg * home_attack * away_defence
    baseline_away = league_away_avg * away_attack * home_defence

    try:
        forecasts = forecast_goal_sequences([
            home_scored,
            home_conceded,
            away_scored,
            away_conceded,
        ])
    except TimesFMError as exc:
        return {
            "available": False,
            "reason": str(exc),
        }

    tfm_home_scored, tfm_home_conceded, tfm_away_scored, tfm_away_conceded = forecasts

    tfm_home = (
        0.5 * tfm_home_scored
        + 0.5 * tfm_away_conceded
    )

    tfm_away = (
        0.5 * tfm_away_scored
        + 0.5 * tfm_home_conceded
    )

    home_lambda = (
        (1.0 - TIMESFM_WEIGHT) * baseline_home
        + TIMESFM_WEIGHT * tfm_home
    )

    away_lambda = (
        (1.0 - TIMESFM_WEIGHT) * baseline_away
        + TIMESFM_WEIGHT * tfm_away
    )

    home_lambda = max(0.15, min(home_lambda, 4.5))
    away_lambda = max(0.15, min(away_lambda, 4.5))

    return {
        "home_expected_goals": home_lambda,
        "away_expected_goals": away_lambda,
        "baseline_home_expected_goals": baseline_home,
        "baseline_away_expected_goals": baseline_away,
        "timesfm_home_forecast": tfm_home,
        "timesfm_away_forecast": tfm_away,
        "home_history_count": len(home_scored),
        "away_history_count": len(away_scored),
    }


def analyse_fixture(db: Session, fixture: Fixture):
    expected = estimate_expected_goals(db, fixture)

    if expected is None:
        return {
            "available": False,
            "reason": (
                "Insufficient historical results for this competition "
                "or team."
            ),
            "fixture_id": fixture.id,
        }

    if expected.get("available") is False:
        return {
            "available": False,
            "reason": expected["reason"],
            "fixture_id": fixture.id,
        }

    matrix = goal_matrix(
        expected["home_expected_goals"],
        expected["away_expected_goals"],
    )

    return {
        "available": True,
        "fixture_id": fixture.id,
        "home_team": fixture.home_team,
        "away_team": fixture.away_team,
        "league": fixture.league_name,
        "expected_goals": expected,
        "probabilities": calculate_market_probabilities(matrix),
        "model_version": MODEL_VERSION,
    }

import math
from collections import defaultdict

from sqlalchemy.orm import Session

from backend.models import Fixture


MODEL_VERSION = "poisson-1.0"
MAX_GOALS = 10
MIN_TEAM_HOME_MATCHES = 4
MIN_TEAM_AWAY_MATCHES = 4
PRIOR_MATCHES = 5.0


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

    matrix = []

    for home_goals in range(MAX_GOALS + 1):
        row = []

        for away_goals in range(MAX_GOALS + 1):
            row.append(
                home_distribution[home_goals]
                * away_distribution[away_goals]
            )

        matrix.append(row)

    return matrix


def calculate_market_probabilities(matrix):
    home_win = 0.0
    draw = 0.0
    away_win = 0.0

    over_15 = 0.0
    over_25 = 0.0
    over_35 = 0.0

    btts_yes = 0.0

    for home_goals, row in enumerate(matrix):
        for away_goals, probability in enumerate(row):
            if home_goals > away_goals:
                home_win += probability
            elif home_goals == away_goals:
                draw += probability
            else:
                away_win += probability

            total_goals = home_goals + away_goals

            if total_goals >= 2:
                over_15 += probability

            if total_goals >= 3:
                over_25 += probability

            if total_goals >= 4:
                over_35 += probability

            if home_goals > 0 and away_goals > 0:
                btts_yes += probability

    total_probability = home_win + draw + away_win

    # The finite goal grid leaves a tiny probability tail.
    # Normalise the 1X2 probabilities to avoid a total below 1.
    if total_probability > 0:
        home_win /= total_probability
        draw /= total_probability
        away_win /= total_probability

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


def _weighted_average(values, prior, prior_count=PRIOR_MATCHES):
    if not values:
        return prior

    return (
        sum(values) + prior * prior_count
    ) / (
        len(values) + prior_count
    )


def estimate_expected_goals(
    db: Session,
    fixture: Fixture
):
    if not fixture.league_id:
        return None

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

    if len(matches) < 20:
        return None

    league_home_goals = [
        m.home_goals for m in matches
    ]

    league_away_goals = [
        m.away_goals for m in matches
    ]

    league_home_avg = sum(league_home_goals) / len(matches)
    league_away_avg = sum(league_away_goals) / len(matches)

    if league_home_avg <= 0 or league_away_avg <= 0:
        return None

    home_scored = []
    home_conceded = []

    away_scored = []
    away_conceded = []

    for match in matches:
        if match.home_team == fixture.home_team:
            home_scored.append(match.home_goals)
            home_conceded.append(match.away_goals)

        if match.away_team == fixture.home_team:
            home_scored.append(match.away_goals)
            home_conceded.append(match.home_goals)

        if match.away_team == fixture.away_team:
            away_scored.append(match.away_goals)
            away_conceded.append(match.home_goals)

        if match.home_team == fixture.away_team:
            away_scored.append(match.home_goals)
            away_conceded.append(match.away_goals)

    home_at_home = [
        m for m in matches
        if m.home_team == fixture.home_team
    ]

    away_at_away = [
        m for m in matches
        if m.away_team == fixture.away_team
    ]

    if len(home_at_home) < MIN_TEAM_HOME_MATCHES:
        return None

    if len(away_at_away) < MIN_TEAM_AWAY_MATCHES:
        return None

    home_attack = (
        _weighted_average(home_scored, league_home_avg)
        / league_home_avg
    )

    away_defence = (
        _weighted_average(away_conceded, league_home_avg)
        / league_home_avg
    )

    away_attack = (
        _weighted_average(away_scored, league_away_avg)
        / league_away_avg
    )

    home_defence = (
        _weighted_average(home_conceded, league_away_avg)
        / league_away_avg
    )

    home_lambda = (
        league_home_avg * home_attack * away_defence
    )

    away_lambda = (
        league_away_avg * away_attack * home_defence
    )

    # Guard against implausible numerical extremes.
    home_lambda = max(0.15, min(home_lambda, 4.5))
    away_lambda = max(0.15, min(away_lambda, 4.5))

    return {
        "home_expected_goals": home_lambda,
        "away_expected_goals": away_lambda,
        "home_history_count": len(home_scored),
        "away_history_count": len(away_scored),
    }


def analyse_fixture(db: Session, fixture: Fixture):
    expected = estimate_expected_goals(db, fixture)

    if expected is None:
        return {
            "available": False,
            "reason": (
                "Insufficient historical data for this competition "
                "and these teams."
            ),
            "fixture_id": fixture.id,
        }

    matrix = goal_matrix(
        expected["home_expected_goals"],
        expected["away_expected_goals"]
    )

    probabilities = calculate_market_probabilities(matrix)

    return {
        "available": True,
        "fixture_id": fixture.id,
        "home_team": fixture.home_team,
        "away_team": fixture.away_team,
        "league": fixture.league_name,
        "expected_goals": expected,
        "probabilities": probabilities,
        "model_version": MODEL_VERSION,
              }

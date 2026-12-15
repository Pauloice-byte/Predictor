import math
from collections import defaultdict

MODEL_VERSION = "predictor-poisson-1.0"

MIN_TEAM_MATCHES = 5
MAX_GOALS = 10
SHRINKAGE_MATCHES = 8


def poisson_probability(goals, expected_goals):
    if expected_goals <= 0:
        return 1.0 if goals == 0 else 0.0

    return (
        math.exp(-expected_goals)
        * expected_goals ** goals
        / math.factorial(goals)
    )


def goal_distribution(expected_goals):
    probabilities = [
        poisson_probability(i, expected_goals)
        for i in range(MAX_GOALS + 1)
    ]

    # Include the small probability of 11 or more goals
    remaining = max(0.0, 1.0 - sum(probabilities))
    probabilities[-1] += remaining

    return probabilities


def team_statistics(matches):
    stats = defaultdict(lambda: {
        "played": 0,
        "scored": 0,
        "conceded": 0
    })

    for match in matches:
        home = match["home_team"]
        away = match["away_team"]

        hg = int(match["home_goals"])
        ag = int(match["away_goals"])

        stats[home]["played"] += 1
        stats[home]["scored"] += hg
        stats[home]["conceded"] += ag

        stats[away]["played"] += 1
        stats[away]["scored"] += ag
        stats[away]["conceded"] += hg

    return stats


def shrink_factor(sample_size):
    return sample_size / (
        sample_size + SHRINKAGE_MATCHES
    )


def calculate_expected_goals(
    home_team,
    away_team,
    matches
):
    if not matches:
        raise ValueError(
            "Insufficient historical data."
        )

    stats = team_statistics(matches)

    if home_team not in stats or away_team not in stats:
        raise ValueError(
            "No historical data for one or both teams."
        )

    home_stats = stats[home_team]
    away_stats = stats[away_team]

    if (
        home_stats["played"] < MIN_TEAM_MATCHES
        or away_stats["played"] < MIN_TEAM_MATCHES
    ):
        raise ValueError(
            "Each team needs at least "
            f"{MIN_TEAM_MATCHES} historical matches."
        )

    total_home_goals = sum(
        int(m["home_goals"]) for m in matches
    )

    total_away_goals = sum(
        int(m["away_goals"]) for m in matches
    )

    match_count = len(matches)

    league_home_avg = (
        total_home_goals / match_count
    )

    league_away_avg = (
        total_away_goals / match_count
    )

    if league_home_avg <= 0 or league_away_avg <= 0:
        raise ValueError(
            "Invalid league scoring averages."
        )

    home_attack = (
        home_stats["scored"] / home_stats["played"]
    ) / league_home_avg

    home_defence = (
        home_stats["conceded"] / home_stats["played"]
    ) / league_away_avg

    away_attack = (
        away_stats["scored"] / away_stats["played"]
    ) / league_away_avg

    away_defence = (
        away_stats["conceded"] / away_stats["played"]
    ) / league_home_avg

    home_weight = shrink_factor(home_stats["played"])
    away_weight = shrink_factor(away_stats["played"])

    home_attack = (
        1 + (home_attack - 1) * home_weight
    )

    home_defence = (
        1 + (home_defence - 1) * home_weight
    )

    away_attack = (
        1 + (away_attack - 1) * away_weight
    )

    away_defence = (
        1 + (away_defence - 1) * away_weight
    )

    expected_home = (
        league_home_avg
        * home_attack
        * away_defence
    )

    expected_away = (
        league_away_avg
        * away_attack
        * home_defence
    )

    # Prevent implausible values from destabilising
    # the initial baseline model.
    expected_home = max(
        0.15, min(expected_home, 4.5)
    )

    expected_away = max(
        0.15, min(expected_away, 4.5)
    )

    return expected_home, expected_away


def calculate_markets(expected_home, expected_away):
    home_dist = goal_distribution(expected_home)
    away_dist = goal_distribution(expected_away)

    home_win = 0.0
    draw = 0.0
    away_win = 0.0

    over_15 = 0.0
    over_25 = 0.0
    over_35 = 0.0

    btts_yes = 0.0

    for home_goals, hp in enumerate(home_dist):
        for away_goals, ap in enumerate(away_dist):

            probability = hp * ap
            total_goals = home_goals + away_goals

            if home_goals > away_goals:
                home_win += probability
            elif home_goals == away_goals:
                draw += probability
            else:
                away_win += probability

            if total_goals >= 2:
                over_15 += probability

            if total_goals >= 3:
                over_25 += probability

            if total_goals >= 4:
                over_35 += probability

            if home_goals > 0 and away_goals > 0:
                btts_yes += probability

    markets = {
        "1X2": {
            "Home": home_win,
            "Draw": draw,
            "Away": away_win
        },
        "DOUBLE_CHANCE": {
            "1X": home_win + draw,
            "X2": away_win + draw,
            "12": home_win + away_win
        },
        "TOTAL_GOALS": {
            "Over 1.5": over_15,
            "Under 1.5": 1 - over_15,
            "Over 2.5": over_25,
            "Under 2.5": 1 - over_25,
            "Over 3.5": over_35,
            "Under 3.5": 1 - over_35
        },
        "BTTS": {
            "Yes": btts_yes,
            "No": 1 - btts_yes
        }
    }

    return markets


def predict_fixture(
    home_team,
    away_team,
    matches
):
    expected_home, expected_away = (
        calculate_expected_goals(
            home_team,
            away_team,
            matches
        )
    )

    return {
        "home_team": home_team,
        "away_team": away_team,
        "expected_home_goals": round(
            expected_home, 3
        ),
        "expected_away_goals": round(
            expected_away, 3
        ),
        "model_version": MODEL_VERSION,
        "markets": calculate_markets(
            expected_home,
            expected_away
        )
  }

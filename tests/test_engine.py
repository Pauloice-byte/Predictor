from backend.engine.poisson import (
    goal_matrix,
    calculate_market_probabilities,
)
from backend.engine.accumulator import choose_accumulator


def test_goal_matrix_probabilities_are_valid():
    matrix = goal_matrix(1.45, 1.10)

    assert len(matrix) == 11
    assert all(len(row) == 11 for row in matrix)

    total = sum(
        probability
        for row in matrix
        for probability in row
    )

    assert 0.99 < total <= 1.001


def test_market_probabilities_are_valid():
    matrix = goal_matrix(1.45, 1.10)
    markets = calculate_market_probabilities(matrix)

    assert abs(
        sum(markets["1X2"].values()) - 1.0
    ) < 0.000001

    assert 0 <= markets["BTTS"]["Yes"] <= 1
    assert 0 <= markets["BTTS"]["No"] <= 1

    assert abs(
        markets["BTTS"]["Yes"]
        + markets["BTTS"]["No"]
        - 1.0
    ) < 0.000001


def test_double_chance_probabilities():
    matrix = goal_matrix(1.45, 1.10)
    markets = calculate_market_probabilities(matrix)

    assert abs(
        markets["DOUBLE_CHANCE"]["1X"]
        + markets["DOUBLE_CHANCE"]["Away"]
        - 1.0
    ) < 0.000001

    assert abs(
        markets["DOUBLE_CHANCE"]["X2"]
        + markets["DOUBLE_CHANCE"]["Home"]
        - 1.0
    ) < 0.000001


def test_accumulator_respects_odds_range():
    candidates = [
        {
            "fixture_id": 1,
            "home_team": "Team A",
            "away_team": "Team B",
            "odds": 1.25,
            "probability": 0.85,
            "market": "1X2",
            "selection": "Home",
            "bookmaker": "PremierBet",
        },
        {
            "fixture_id": 2,
            "home_team": "Team C",
            "away_team": "Team D",
            "odds": 1.20,
            "probability": 0.85,
            "market": "1X2",
            "selection": "Home",
            "bookmaker": "PremierBet",
        },
    ]

    result = choose_accumulator(candidates)

    assert result is not None
    assert 1.40 <= result["total_odds"] <= 1.55
    assert len(result["legs"]) <= 3


def test_accumulator_rejects_repeated_team():
    candidates = [
        {
            "fixture_id": 1,
            "home_team": "Team A",
            "away_team": "Team B",
            "odds": 1.25,
            "probability": 0.85,
            "market": "1X2",
            "selection": "Home",
            "bookmaker": "PremierBet",
        },
        {
            "fixture_id": 2,
            "home_team": "Team A",
            "away_team": "Team C",
            "odds": 1.20,
            "probability": 0.85,
            "market": "1X2",
            "selection": "Home",
            "bookmaker": "PremierBet",
        },
    ]

    result = choose_accumulator(candidates)

    assert result is None

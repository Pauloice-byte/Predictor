import re


def evaluate_selection(
    market,
    selection,
    home_goals,
    away_goals
):
    market = market.upper().strip()
    selection = selection.strip()

    total = home_goals + away_goals

    if market == "1X2":
        if selection == "Home":
            return "won" if home_goals > away_goals else "lost"

        if selection == "Draw":
            return "won" if home_goals == away_goals else "lost"

        if selection == "Away":
            return "won" if away_goals > home_goals else "lost"

    elif market == "DOUBLE_CHANCE":
        if selection == "1X":
            return "won" if home_goals >= away_goals else "lost"

        if selection == "X2":
            return "won" if away_goals >= home_goals else "lost"

        if selection == "12":
            return "won" if home_goals != away_goals else "lost"

    elif market == "BTTS":
        both_scored = home_goals > 0 and away_goals > 0

        if selection == "Yes":
            return "won" if both_scored else "lost"

        if selection == "No":
            return "won" if not both_scored else "lost"

    elif market == "TOTAL_GOALS":
        match = re.fullmatch(
            r"(Over|Under)\s+(\d+(?:\.\d+)?)",
            selection,
            flags=re.IGNORECASE
        )

        if not match:
            raise ValueError(
                f"Unsupported total-goals selection: {selection}"
            )

        direction = match.group(1).lower()
        line = float(match.group(2))

        if direction == "over":
            return "won" if total > line else "lost"

        return "won" if total < line else "lost"

    raise ValueError(
        f"Unsupported market or selection: {market} / {selection}"
    )


def settle_fixture(db, fixture_id, home_goals, away_goals):
    legs = db.execute("""
        SELECT
            rl.id,
            rl.recommendation_id,
            rl.market,
            rl.selection
        FROM recommendation_legs rl
        WHERE rl.fixture_id = ?
    """, (fixture_id,)).fetchall()

    updated_legs = 0

    for leg in legs:
        result = evaluate_selection(
            leg["market"],
            leg["selection"],
            home_goals,
            away_goals
        )

        db.execute("""
            UPDATE recommendation_legs
            SET result = ?
            WHERE id = ?
        """, (
            result,
            leg["id"]
        ))

        updated_legs += 1

    recommendation_ids = list({
        leg["recommendation_id"] for leg in legs
    })

    for recommendation_id in recommendation_ids:
        recommendation_legs = db.execute("""
            SELECT result
            FROM recommendation_legs
            WHERE recommendation_id = ?
        """, (recommendation_id,)).fetchall()

        results = [row["result"] for row in recommendation_legs]

        if any(result == "lost" for result in results):
            status = "lost"
        elif results and all(result == "won" for result in results):
            status = "won"
        else:
            status = "pending"

        db.execute("""
            UPDATE recommendations
            SET status = ?
            WHERE id = ?
        """, (
            status,
            recommendation_id
        ))

    return updated_legs

from datetime import (
    date,
    timedelta,
    datetime,
    timezone,
)
from zoneinfo import ZoneInfo
import re

from sqlalchemy.orm import Session

from backend.config import (
    APP_TIMEZONE,
    API_FOOTBALL_LEAGUES,
    PREFERRED_BOOKMAKER,
)
from backend.data.apifootball import APIFootball
from backend.models import Fixture, Odds, SyncLog


FINISHED_STATUSES = {"FT", "AET", "PEN"}
CANCELLED_STATUSES = {"CANC", "ABD", "AWD", "WO"}


def local_today():
    return datetime.now(
        ZoneInfo(APP_TIMEZONE)
    ).date()


def normalise_name(value: str):
    return re.sub(
        r"[^a-z0-9]",
        "",
        (value or "").casefold()
    )


def status_name(code: str):
    if code in FINISHED_STATUSES:
        return "finished"

    if code in CANCELLED_STATUSES:
        return "cancelled"

    if code in {"1H", "2H", "HT", "ET", "P", "LIVE"}:
        return "live"

    return "scheduled"


def save_fixture(db: Session, item: dict):
    fixture_data = item.get("fixture", {})
    league_data = item.get("league", {})
    teams_data = item.get("teams", {})
    goals_data = item.get("goals", {})

    external_id = str(fixture_data.get("id", ""))

    if not external_id:
        return False

    league_id = league_data.get("id")

    if (
        API_FOOTBALL_LEAGUES
        and league_id not in API_FOOTBALL_LEAGUES
    ):
        return False

    home = teams_data.get("home", {}).get("name")
    away = teams_data.get("away", {}).get("name")
    kickoff = fixture_data.get("date")

    if not home or not away or not kickoff:
        return False

    status_code = (
        fixture_data.get("status", {}).get("short", "NS")
    )

    fixture = (
        db.query(Fixture)
        .filter(Fixture.external_id == external_id)
        .first()
    )

    if fixture is None:
        fixture = Fixture(
            external_id=external_id,
            source="api-football",
        )
        db.add(fixture)

    fixture.league_id = league_id
    fixture.league_name = (
        league_data.get("name") or "Unknown"
    )
    fixture.season = league_data.get("season")
    fixture.home_team = home
    fixture.away_team = away
    fixture.kickoff = kickoff
    fixture.status = status_name(status_code)

    if status_code in FINISHED_STATUSES:
        home_goals = goals_data.get("home")
        away_goals = goals_data.get("away")

        if home_goals is not None and away_goals is not None:
            fixture.home_goals = int(home_goals)
            fixture.away_goals = int(away_goals)

    db.flush()
    return True


def normalise_market(bet_name: str, value: str):
    name = (bet_name or "").strip().lower()
    selection = (value or "").strip()

    if name in {
        "match winner",
        "fulltime result",
        "full time result",
        "1x2",
    }:
        if selection in {"Home", "Draw", "Away"}:
            return "1X2", selection

    if name == "double chance":
        mapping = {
            "Home/Draw": "1X",
            "Draw/Home": "1X",
            "Home or Draw": "1X",
            "Draw/Away": "X2",
            "Away/Draw": "X2",
            "Draw or Away": "X2",
            "Home/Away": "12",
            "Away/Home": "12",
            "Home or Away": "12",
        }

        if selection in mapping:
            return "DOUBLE_CHANCE", mapping[selection]

    if name in {
        "both teams score",
        "both teams to score",
        "btts",
    }:
        if selection.lower() == "yes":
            return "BTTS", "Yes"

        if selection.lower() == "no":
            return "BTTS", "No"

    if name in {
        "goals over/under",
        "over/under",
        "total goals",
    }:
        cleaned = selection.replace(",", ".")
        parts = cleaned.split()

        if len(parts) == 2 and parts[0].lower() in {
            "over",
            "under",
        }:
            try:
                line = float(parts[1])

                if line in {1.5, 2.5, 3.5}:
                    direction = parts[0].capitalize()
                    return (
                        "TOTAL_GOALS",
                        f"{direction} {line:.1f}",
                    )
            except ValueError:
                pass

    return None


def save_odds(db: Session, item: dict):
    external_id = str(
        item.get("fixture", {}).get("id", "")
    )

    fixture = (
        db.query(Fixture)
        .filter(Fixture.external_id == external_id)
        .first()
    )

    if fixture is None:
        return 0

    saved = 0
    preferred = normalise_name(PREFERRED_BOOKMAKER)

    for bookmaker in item.get("bookmakers", []):
        bookmaker_name = bookmaker.get("name", "")

        if normalise_name(bookmaker_name) != preferred:
            continue

        for bet in bookmaker.get("bets", []):
            for value in bet.get("values", []):
                normalised = normalise_market(
                    bet.get("name", ""),
                    value.get("value", ""),
                )

                if normalised is None:
                    continue

                market, selection = normalised

                try:
                    price = float(value.get("odd"))
                except (TypeError, ValueError):
                    continue

                if not 1 < price <= 1000:
                    continue

                existing = (
                    db.query(Odds)
                    .filter(
                        Odds.fixture_id == fixture.id,
                        Odds.bookmaker == bookmaker_name,
                        Odds.market == market,
                        Odds.selection == selection,
                    )
                    .first()
                )

                if existing is None:
                    existing = Odds(
                        fixture_id=fixture.id,
                        bookmaker=bookmaker_name,
                        market=market,
                        selection=selection,
                        decimal_odds=price,
                        source="api-football",
                    )
                    db.add(existing)
                else:
                    existing.decimal_odds = price
                    existing.source = "api-football"
                    existing.captured_at = datetime.now(
                        timezone.utc
                    )

                saved += 1

    return saved


def sync_historical_seasons(db: Session, provider: APIFootball):
    if not API_FOOTBALL_LEAGUES:
        raise RuntimeError(
            "No API_FOOTBALL_LEAGUES have been configured."
        )

    current_year = local_today().year
    seasons = [current_year - 1, current_year]

    processed = 0
    errors = []

    for league_id in API_FOOTBALL_LEAGUES:
        for season in seasons:
            existing_count = (
                db.query(Fixture)
                .filter(
                    Fixture.league_id == league_id,
                    Fixture.season == season,
                    Fixture.status == "finished",
                    Fixture.home_goals.isnot(None),
                    Fixture.away_goals.isnot(None),
                )
                .count()
            )

            # A season with sufficient results is already cached.
            if existing_count >= 20:
                continue

            try:
                items = provider.fixtures_for_league_season(
                    league_id,
                    season,
                )

                count = 0

                for item in items:
                    if save_fixture(db, item):
                        count += 1

                db.commit()
                processed += count

            except Exception as exc:
                db.rollback()
                errors.append(
                    f"League {league_id}, season {season}: {exc}"
                )

    return {
        "fixtures_processed": processed,
        "errors": errors,
    }


def sync_recent_data(db: Session):
    provider = APIFootball()

    if not provider.configured:
        raise RuntimeError(
            "API-Football is not configured. "
            "Add API_FOOTBALL_KEY."
        )

    today = local_today()

    fixture_count = 0
    odds_count = 0
    errors = []

    historical = sync_historical_seasons(db, provider)
    errors.extend(historical["errors"])

    # Refresh recent results and upcoming fixtures.
    dates = [
        today + timedelta(days=offset)
        for offset in range(-6, 8)
    ]

    for target_date in dates:
        try:
            items = provider.fixtures_for_date(target_date)

            for item in items:
                if save_fixture(db, item):
                    fixture_count += 1

            db.commit()

        except Exception as exc:
            db.rollback()
            errors.append(
                f"Fixtures {target_date.isoformat()}: {exc}"
            )

    # Include today's odds and the next seven days.
    for offset in range(0, 8):
        target_date = today + timedelta(days=offset)

        try:
            items = provider.odds_for_date(target_date)

            for item in items:
                odds_count += save_odds(db, item)

            db.commit()

        except Exception as exc:
            db.rollback()
            errors.append(
                f"Odds {target_date.isoformat()}: {exc}"
            )

    log = SyncLog(
        provider="API-Football",
        operation="daily-sync",
        status="partial" if errors else "success",
        message=" | ".join(errors) if errors else "Sync completed.",
        records_processed=(
            historical["fixtures_processed"]
            + fixture_count
            + odds_count
        ),
    )

    db.add(log)
    db.commit()

    return {
        "status": "partial" if errors else "success",
        "historical_fixtures_processed": (
            historical["fixtures_processed"]
        ),
        "fixtures_processed": fixture_count,
        "odds_processed": odds_count,
        "errors": errors,
            }

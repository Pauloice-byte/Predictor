import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent.parent

DATABASE_PATH = os.getenv(
    "DATABASE_PATH",
    str(ROOT / "data" / "predictor.db")
)

Path(DATABASE_PATH).parent.mkdir(
    parents=True,
    exist_ok=True
)


@contextmanager
def get_db():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with get_db() as db:

        db.execute("""
        CREATE TABLE IF NOT EXISTS teams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS fixtures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_id TEXT UNIQUE,
            competition TEXT,
            home_team TEXT NOT NULL,
            away_team TEXT NOT NULL,
            kickoff TEXT NOT NULL,
            status TEXT DEFAULT 'scheduled',
            home_goals INTEGER,
            away_goals INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS historical_matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            competition TEXT,
            match_date TEXT,
            home_team TEXT NOT NULL,
            away_team TEXT NOT NULL,
            home_goals INTEGER NOT NULL,
            away_goals INTEGER NOT NULL,
            source TEXT DEFAULT 'manual'
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS odds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fixture_id INTEGER NOT NULL,
            market TEXT NOT NULL,
            selection TEXT NOT NULL,
            decimal_odds REAL NOT NULL,
            bookmaker TEXT DEFAULT 'Manual',
            captured_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (fixture_id) REFERENCES fixtures(id),
            UNIQUE(fixture_id, market, selection, bookmaker)
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recommendation_date TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL,
            total_odds REAL,
            estimated_probability REAL,
            expected_value REAL,
            model_version TEXT,
            explanation TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS recommendation_legs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recommendation_id INTEGER NOT NULL,
            fixture_id INTEGER NOT NULL,
            market TEXT NOT NULL,
            selection TEXT NOT NULL,
            decimal_odds REAL NOT NULL,
            estimated_probability REAL NOT NULL,
            result TEXT DEFAULT 'pending',
            FOREIGN KEY (recommendation_id)
                REFERENCES recommendations(id),
            FOREIGN KEY (fixture_id)
                REFERENCES fixtures(id)
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS model_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_date TEXT NOT NULL,
            metric_name TEXT NOT NULL,
            metric_value REAL,
            model_version TEXT
        )
        """)

        db.execute("""
        CREATE INDEX IF NOT EXISTS idx_fixture_kickoff
        ON fixtures(kickoff)
        """)

        db.execute("""
        CREATE INDEX IF NOT EXISTS idx_history_teams
        ON historical_matches(home_team, away_team)
        """)

        db.execute("""
        CREATE INDEX IF NOT EXISTS idx_odds_fixture
        ON odds(fixture_id)
        """)


def add_fixture(
    home_team,
    away_team,
    kickoff,
    competition="",
    external_id=None
):
    with get_db() as db:
        cursor = db.execute("""
            INSERT INTO fixtures (
                external_id,
                competition,
                home_team,
                away_team,
                kickoff
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            external_id,
            competition,
            home_team,
            away_team,
            kickoff
        ))

        return cursor.lastrowid


def add_historical_match(
    home_team,
    away_team,
    home_goals,
    away_goals,
    match_date,
    competition=""
):
    with get_db() as db:
        db.execute("""
            INSERT INTO historical_matches (
                competition,
                match_date,
                home_team,
                away_team,
                home_goals,
                away_goals
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            competition,
            match_date,
            home_team,
            away_team,
            home_goals,
            away_goals
        ))


def add_odds(
    fixture_id,
    market,
    selection,
    decimal_odds,
    bookmaker="Manual"
):
    if decimal_odds <= 1:
        raise ValueError("Decimal odds must be greater than 1.")

    with get_db() as db:
        db.execute("""
            INSERT INTO odds (
                fixture_id,
                market,
                selection,
                decimal_odds,
                bookmaker
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(
                fixture_id,
                market,
                selection,
                bookmaker
            )
            DO UPDATE SET
                decimal_odds = excluded.decimal_odds,
                captured_at = CURRENT_TIMESTAMP
        """, (
            fixture_id,
            market,
            selection,
            decimal_odds,
            bookmaker
        ))


def get_fixtures():
    with get_db() as db:
        rows = db.execute("""
            SELECT *
            FROM fixtures
            WHERE status = 'scheduled'
            ORDER BY kickoff ASC
        """).fetchall()

        return [dict(row) for row in rows]


def get_historical_matches():
    with get_db() as db:
        rows = db.execute("""
            SELECT *
            FROM historical_matches
            ORDER BY match_date ASC
        """).fetchall()

        return [dict(row) for row in rows]


def get_odds_for_fixture(fixture_id):
    with get_db() as db:
        rows = db.execute("""
            SELECT *
            FROM odds
            WHERE fixture_id = ?
            ORDER BY captured_at DESC
        """, (fixture_id,)).fetchall()

        return [dict(row) for row in rows]


def get_latest_recommendation():
    with get_db() as db:
        row = db.execute("""
            SELECT *
            FROM recommendations
            ORDER BY recommendation_date DESC
            LIMIT 1
        """).fetchone()

        if not row:
            return None

        recommendation = dict(row)

        legs = db.execute("""
            SELECT
                rl.*,
                f.home_team,
                f.away_team,
                f.kickoff,
                f.competition
            FROM recommendation_legs rl
            JOIN fixtures f ON f.id = rl.fixture_id
            WHERE rl.recommendation_id = ?
        """, (recommendation["id"],)).fetchall()

        recommendation["legs"] = [
            dict(leg) for leg in legs
        ]

        return recommendation

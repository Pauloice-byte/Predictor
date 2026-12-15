import os
import secrets
import csv
import io

from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    HTTPException,
    Header,
    Depends,
    UploadFile,
    File
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.db import (
    init_db,
    get_db,
    add_fixture,
    add_historical_match,
    add_odds,
    get_fixtures,
    get_historical_matches,
    get_latest_recommendation
)

from backend.model import (
    predict_fixture,
    MODEL_VERSION
)
from backend.settlement import settle_fixture

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")

FRONTEND = ROOT / "frontend"

ADMIN_PASSWORD = os.getenv(
    "ADMIN_PASSWORD",
    ""
)

app = FastAPI(
    title="Predictor API",
    version="1.0.0",
    description="Football forecasting and accumulator analysis."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Admin-Key"]
)


@app.on_event("startup")
def startup():
    init_db()


def require_admin(
    x_admin_key: Optional[str] = Header(
        default=None,
        alias="X-Admin-Key"
    )
):
    if not ADMIN_PASSWORD:
        raise HTTPException(
            status_code=503,
            detail="Administration is not configured."
        )

    if not x_admin_key or not secrets.compare_digest(
        x_admin_key,
        ADMIN_PASSWORD
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid administrator password."
        )

    return True


class FixtureInput(BaseModel):
    home_team: str = Field(min_length=2, max_length=100)
    away_team: str = Field(min_length=2, max_length=100)
    kickoff: str
    competition: str = Field(default="", max_length=150)
    external_id: Optional[str] = None


class HistoricalInput(BaseModel):
    home_team: str = Field(min_length=2, max_length=100)
    away_team: str = Field(min_length=2, max_length=100)
    home_goals: int = Field(ge=0, le=30)
    away_goals: int = Field(ge=0, le=30)
    match_date: str
    competition: str = Field(default="", max_length=150)


class OddsInput(BaseModel):
    fixture_id: int = Field(gt=0)
    market: str
    selection: str
    decimal_odds: float = Field(gt=1, le=1000)
    bookmaker: str = Field(default="Manual", max_length=100)


def validate_date(value):
    try:
        datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=400,
            detail="Date must use ISO 8601 format."
        )


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "application": "Predictor",
        "model_version": MODEL_VERSION,
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat()
    }


@app.get("/api/fixtures")
def fixtures():
    return {
        "fixtures": get_fixtures()
    }


@app.get("/api/fixtures/{fixture_id}/analysis")
def fixture_analysis(fixture_id: int):

    with get_db() as db:
        fixture = db.execute("""
            SELECT *
            FROM fixtures
            WHERE id = ?
        """, (fixture_id,)).fetchone()

    if not fixture:
        raise HTTPException(
            status_code=404,
            detail="Fixture not found."
        )

    matches = get_historical_matches()

    try:
        analysis = predict_fixture(
            fixture["home_team"],
            fixture["away_team"],
            matches
        )
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        )

    analysis["fixture_id"] = fixture_id
    analysis["kickoff"] = fixture["kickoff"]
    analysis["competition"] = fixture["competition"]

    return analysis


@app.get("/api/recommendation/latest")
def latest_recommendation():
    recommendation = get_latest_recommendation()

    if not recommendation:
        return {
            "status": "no_recommendation",
            "message": "No recommendation has been published yet."
        }

    return recommendation


@app.get("/api/history")
def history():

    with get_db() as db:
        recommendations = db.execute("""
            SELECT *
            FROM recommendations
            ORDER BY recommendation_date DESC
            LIMIT 100
        """).fetchall()

        output = []

        for row in recommendations:
            item = dict(row)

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
            """, (item["id"],)).fetchall()

            item["legs"] = [
                dict(leg) for leg in legs
            ]

            output.append(item)

    return {
        "recommendations": output
    }


@app.get("/api/performance")
def performance():

    with get_db() as db:
        totals = db.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(
                    CASE WHEN status = 'won'
                    THEN 1 ELSE 0 END
                ) AS won,
                SUM(
                    CASE WHEN status = 'lost'
                    THEN 1 ELSE 0 END
                ) AS lost,
                SUM(
                    CASE WHEN status = 'pending'
                    THEN 1 ELSE 0 END
                ) AS pending,
                SUM(
                    CASE WHEN status = 'won'
                    THEN total_odds - 1
                    WHEN status = 'lost'
                    THEN -1
                    ELSE 0 END
                ) AS net_units
            FROM recommendations
            WHERE status IN ('won', 'lost', 'pending')
        """).fetchone()

    total = totals["total"] or 0
    won = totals["won"] or 0
    lost = totals["lost"] or 0
    pending = totals["pending"] or 0
    settled = won + lost

    net_units = float(totals["net_units"] or 0)

    roi = (
        net_units / settled * 100
        if settled else None
    )

    success_rate = (
        won / settled * 100
        if settled else None
    )

    return {
        "total": total,
        "won": won,
        "lost": lost,
        "pending": pending,
        "settled": settled,
        "net_units": round(net_units, 4),
        "roi": round(roi, 2) if roi is not None else None,
        "success_rate": (
            round(success_rate, 2)
            if success_rate is not None
            else None
        ),
        "staking_method": "One unit per accumulator"
    }
@app.post(
    "/api/admin/fixtures/{fixture_id}/result",
    dependencies=[Depends(require_admin)]
)
def enter_fixture_result(
    fixture_id: int,
    data: dict
):
    try:
        home_goals = int(data["home_goals"])
        away_goals = int(data["away_goals"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Provide valid home_goals and away_goals."
        )

    if not 0 <= home_goals <= 30:
        raise HTTPException(
            status_code=400,
            detail="Invalid home score."
        )

    if not 0 <= away_goals <= 30:
        raise HTTPException(
            status_code=400,
            detail="Invalid away score."
        )

    with get_db() as db:
        fixture = db.execute("""
            SELECT id, status
            FROM fixtures
            WHERE id = ?
        """, (fixture_id,)).fetchone()

        if not fixture:
            raise HTTPException(
                status_code=404,
                detail="Fixture not found."
            )

        updated_legs = settle_fixture(
            db,
            fixture_id,
            home_goals,
            away_goals
        )

        db.execute("""
            UPDATE fixtures
            SET status = 'finished',
                home_goals = ?,
                away_goals = ?
            WHERE id = ?
        """, (
            home_goals,
            away_goals,
            fixture_id
        ))

    return {
        "success": True,
        "fixture_id": fixture_id,
        "score": f"{home_goals}-{away_goals}",
        "settled_legs": updated_legs
                }
@app.post(
    "/api/admin/fixtures",
    dependencies=[Depends(require_admin)]
)
def create_fixture(data: FixtureInput):

    if data.home_team.strip().lower() == (
        data.away_team.strip().lower()
    ):
        raise HTTPException(
            status_code=400,
            detail="Home and away teams must be different."
        )

    validate_date(data.kickoff)

    try:
        fixture_id = add_fixture(
            data.home_team.strip(),
            data.away_team.strip(),
            data.kickoff,
            data.competition.strip(),
            data.external_id
        )
    except Exception:
        raise HTTPException(
            status_code=409,
            detail="Fixture could not be saved. Check for duplicates."
        )

    return {
        "success": True,
        "fixture_id": fixture_id
    }


@app.post(
    "/api/admin/historical",
    dependencies=[Depends(require_admin)]
)
def create_historical_match(data: HistoricalInput):

    if data.home_team.strip().lower() == (
        data.away_team.strip().lower()
    ):
        raise HTTPException(
            status_code=400,
            detail="Teams must be different."
        )

    validate_date(data.match_date)

    add_historical_match(
        data.home_team.strip(),
        data.away_team.strip(),
        data.home_goals,
        data.away_goals,
        data.match_date,
        data.competition.strip()
    )

    return {
        "success": True,
        "message": "Historical match saved."
    }


@app.post(
    "/api/admin/odds",
    dependencies=[Depends(require_admin)]
)
def create_odds(data: OddsInput):

    with get_db() as db:
        fixture = db.execute("""
            SELECT id
            FROM fixtures
            WHERE id = ?
        """, (data.fixture_id,)).fetchone()

    if not fixture:
        raise HTTPException(
            status_code=404,
            detail="Fixture not found."
        )

    add_odds(
        data.fixture_id,
        data.market.strip(),
        data.selection.strip(),
        data.decimal_odds,
        data.bookmaker.strip()
    )

    return {
        "success": True,
        "message": "Odds saved."
    }


@app.post(
    "/api/admin/import-results",
    dependencies=[Depends(require_admin)]
)
async def import_results(file: UploadFile = File(...)):

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Upload a CSV file."
        )

    content = await file.read()

    if len(content) > 5_000_000:
        raise HTTPException(
            status_code=413,
            detail="CSV file is too large."
        )

    try:
        decoded = content.decode("utf-8-sig")
        reader = csv.DictReader(
            io.StringIO(decoded)
        )

        required = {
            "match_date",
            "home_team",
            "away_team",
            "home_goals",
            "away_goals"
        }

        if not required.issubset(
            set(reader.fieldnames or [])
        ):
            raise ValueError(
                "CSV is missing required columns."
            )

        rows = list(reader)

        if len(rows) > 10000:
            raise ValueError(
                "Maximum import size is 10,000 matches."
            )

        validated = []

        for row in rows:
            validate_date(row["match_date"])

            home_goals = int(row["home_goals"])
            away_goals = int(row["away_goals"])

            if not 0 <= home_goals <= 30:
                raise ValueError("Invalid home goals.")

            if not 0 <= away_goals <= 30:
                raise ValueError("Invalid away goals.")

            if not row["home_team"].strip():
                raise ValueError("Missing home team.")

            if not row["away_team"].strip():
                raise ValueError("Missing away team.")

            if (
                row["home_team"].strip().lower()
                == row["away_team"].strip().lower()
            ):
                raise ValueError("Duplicate teams in a match.")

            validated.append({
                "match_date": row["match_date"],
                "home_team": row["home_team"].strip(),
                "away_team": row["away_team"].strip(),
                "home_goals": home_goals,
                "away_goals": away_goals,
                "competition": row.get(
                    "competition", ""
                ).strip()
            })

        if not validated:
            raise ValueError("CSV contains no matches.")

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid CSV: {error}"
        )

    with get_db() as db:
        for row in validated:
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
                row["competition"],
                row["match_date"],
                row["home_team"],
                row["away_team"],
                row["home_goals"],
                row["away_goals"]
            ))

    return {
        "success": True,
        "imported": len(validated)
    }


if FRONTEND.exists():

    app.mount(
        "/static",
        StaticFiles(directory=str(FRONTEND)),
        name="static"
    )


@app.get("/")
def homepage():
    index = FRONTEND / "index.html"

    if not index.exists():
        raise HTTPException(
            status_code=404,
            detail="Frontend not installed."
        )

    return FileResponse(index)
    from backend.daily_api import router as daily_router

app.include_router(daily_router)

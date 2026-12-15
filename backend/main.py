from datetime import datetime, timezone
from pathlib import Path
import secrets

from fastapi import (
    FastAPI,
    Depends,
    Header,
    HTTPException,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.config import (
    APP_NAME,
    ADMIN_API_KEY,
    PREFERRED_BOOKMAKER,
)
from backend.database import (
    create_database,
    get_db,
)
from backend.models import (
    DailyRun,
    Fixture,
    Odds,
    Recommendation,
    RecommendationLeg,
    SyncLog,
)
from backend.schemas import (
    FixtureCreate,
    OddsCreate,
    ResultCreate,
)
from backend.engine.poisson import analyse_fixture
from backend.services.sync import sync_recent_data
from backend.services.recommendations import (
    generate_daily_recommendation,
    settle_fixture,
)


ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"

app = FastAPI(
    title=APP_NAME,
    version="1.0.0",
    description="Football analysis and accumulator recommendation platform."
)


@app.on_event("startup")
def startup():
    create_database()


def require_admin(
    x_admin_key: str | None = Header(default=None)
):
    if not ADMIN_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Admin authentication is not configured."
        )

    if not x_admin_key or not secrets.compare_digest(
        x_admin_key,
        ADMIN_API_KEY
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid administrator key."
        )

    return True


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "application": APP_NAME,
        "time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/fixtures")
def list_fixtures(
    days: int = 7,
    db: Session = Depends(get_db)
):
    days = max(1, min(days, 30))

    fixtures = (
        db.query(Fixture)
        .order_by(Fixture.kickoff.asc())
        .limit(1000)
        .all()
    )

    return [
        {
            "id": f.id,
            "external_id": f.external_id,
            "league_id": f.league_id,
            "league_name": f.league_name,
            "home_team": f.home_team,
            "away_team": f.away_team,
            "kickoff": f.kickoff,
            "status": f.status,
            "home_goals": f.home_goals,
            "away_goals": f.away_goals,
        }
        for f in fixtures
    ]


@app.get("/api/fixtures/{fixture_id}/analysis")
def fixture_analysis(
    fixture_id: int,
    db: Session = Depends(get_db)
):
    fixture = db.get(Fixture, fixture_id)

    if fixture is None:
        raise HTTPException(404, "Fixture not found.")

    return analyse_fixture(db, fixture)


@app.get("/api/recommendation/latest")
def latest_recommendation(
    db: Session = Depends(get_db)
):
    recommendation = (
        db.query(Recommendation)
        .order_by(
            Recommendation.recommendation_date.desc()
        )
        .first()
    )

    if recommendation is None:
        return None

    return recommendation_to_dict(recommendation)


@app.get("/api/history")
def recommendation_history(
    limit: int = 50,
    db: Session = Depends(get_db)
):
    limit = max(1, min(limit, 200))

    recommendations = (
        db.query(Recommendation)
        .order_by(
            Recommendation.recommendation_date.desc()
        )
        .limit(limit)
        .all()
    )

    return [
        recommendation_to_dict(item)
        for item in recommendations
    ]


def recommendation_to_dict(item):
    return {
        "id": item.id,
        "recommendation_date": item.recommendation_date,
        "status": item.status,
        "total_odds": item.total_odds,
        "estimated_probability": item.estimated_probability,
        "expected_value": item.expected_value,
        "model_version": item.model_version,
        "bookmaker": item.bookmaker,
        "note": item.note,
        "published_at": (
            item.published_at.isoformat()
            if item.published_at else None
        ),
        "legs": [
            {
                "id": leg.id,
                "fixture_id": leg.fixture_id,
                "home_team": leg.fixture.home_team,
                "away_team": leg.fixture.away_team,
                "kickoff": leg.fixture.kickoff,
                "market": leg.market,
                "selection": leg.selection,
                "odds": leg.odds,
                "probability": leg.probability,
                "result": leg.result,
            }
            for leg in item.legs
        ],
    }


@app.get("/api/performance")
def performance(db: Session = Depends(get_db)):
    settled = (
        db.query(Recommendation)
        .filter(
            Recommendation.status.in_(["won", "lost"])
        )
        .all()
    )

    won = sum(1 for item in settled if item.status == "won")
    lost = sum(1 for item in settled if item.status == "lost")
    total = won + lost

    net_units = 0.0

    for item in settled:
        if item.status == "won":
            net_units += (item.total_odds or 0) - 1
        else:
            net_units -= 1

    roi = (
        (net_units / total) * 100
        if total else 0.0
    )

    success_rate = (
        (won / total) * 100
        if total else 0.0
    )

    return {
        "total": total,
        "won": won,
        "lost": lost,
        "pending": (
            db.query(Recommendation)
            .filter(Recommendation.status == "pending")
            .count()
        ),
        "no_pick": (
            db.query(Recommendation)
            .filter(Recommendation.status == "no_pick")
            .count()
        ),
        "net_units": round(net_units, 4),
        "roi": round(roi, 2),
        "success_rate": round(success_rate, 2),
        "stake_basis": "1 unit per accumulator",
    }


@app.post("/api/admin/verify")
def verify_admin(
    _: bool = Depends(require_admin)
):
    return {"authenticated": True}


@app.post("/api/admin/fixtures")
def create_fixture(
    payload: FixtureCreate,
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin)
):
    fixture = Fixture(
        league_id=payload.league_id,
        league_name=payload.league_name,
        season=payload.season,
        home_team=payload.home_team,
        away_team=payload.away_team,
        kickoff=payload.kickoff,
        status="scheduled",
        source="manual",
    )

    db.add(fixture)
    db.commit()
    db.refresh(fixture)

    return {"id": fixture.id, "created": True}


@app.post("/api/admin/odds")
def create_odds(
    payload: OddsCreate,
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin)
):
    fixture = db.get(Fixture, payload.fixture_id)

    if fixture is None:
        raise HTTPException(404, "Fixture not found.")

    existing = (
        db.query(Odds)
        .filter(
            Odds.fixture_id == payload.fixture_id,
            Odds.bookmaker == payload.bookmaker,
            Odds.market == payload.market.upper(),
            Odds.selection == payload.selection,
        )
        .first()
    )

    if existing:
        existing.decimal_odds = payload.decimal_odds
        existing.source = "manual"
        existing.captured_at = datetime.now(timezone.utc)
    else:
        db.add(
            Odds(
                fixture_id=payload.fixture_id,
                bookmaker=payload.bookmaker,
                market=payload.market.upper(),
                selection=payload.selection,
                decimal_odds=payload.decimal_odds,
                source="manual",
            )
        )

    db.commit()

    return {
        "saved": True,
        "bookmaker": payload.bookmaker,
        "preferred_bookmaker": PREFERRED_BOOKMAKER,
    }


@app.post("/api/admin/fixtures/{fixture_id}/result")
def record_result(
    fixture_id: int,
    payload: ResultCreate,
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin)
):
    fixture = db.get(Fixture, fixture_id)

    if fixture is None:
        raise HTTPException(404, "Fixture not found.")

    result = settle_fixture(
        db,
        fixture,
        payload.home_goals,
        payload.away_goals,
    )

    return {"saved": True, **result}


@app.post("/api/admin/sync")
def admin_sync(
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin)
):
    try:
        return sync_recent_data(db)

    except Exception as exc:
        raise HTTPException(
            502,
            detail=str(exc)
        ) from exc


@app.post("/api/admin/run-daily")
def run_daily(
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin)
):
    today = datetime.now(
        timezone.utc
    ).date().isoformat()

    existing_run = (
        db.query(DailyRun)
        .filter(DailyRun.run_date == today)
        .first()
    )

    if existing_run and existing_run.status == "success":
        return {
            "status": "already_run",
            "message": "A successful daily run already exists.",
        }

    run = existing_run or DailyRun(
        run_date=today,
        status="running",
    )

    run.status = "running"
    run.message = "Daily process started."
    db.add(run)
    db.commit()

    try:
        sync_result = sync_recent_data(db)
        recommendation = generate_daily_recommendation(db)

        run.status = "success"
        run.message = (
            f"Sync: {sync_result['status']}. "
            f"Recommendation: {recommendation.status}."
        )
        run.completed_at = datetime.now(timezone.utc)
        db.commit()

        return {
            "status": "success",
            "sync": sync_result,
            "recommendation": recommendation_to_dict(
                recommendation
            ),
        }

    except Exception as exc:
        db.rollback()

        run = (
            db.query(DailyRun)
            .filter(DailyRun.run_date == today)
            .first()
        )

        if run:
            run.status = "failed"
            run.message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            db.commit()

        raise HTTPException(
            500,
            detail=f"Daily run failed: {exc}"
        ) from exc


@app.get("/")
def homepage():
    index = FRONTEND / "index.html"

    if not index.exists():
        raise HTTPException(404, "Frontend not found.")

    return FileResponse(index)


if FRONTEND.exists():
    app.mount(
        "/static",
        StaticFiles(directory=str(FRONTEND)),
        name="static"
)

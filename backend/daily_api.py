import os
import secrets

from fastapi import APIRouter, Header, HTTPException, Depends

from backend.engine import generate_daily_recommendation

router = APIRouter(prefix="/api/admin", tags=["Administration"])


def verify_admin(
    x_admin_key: str | None = Header(
        default=None,
        alias="X-Admin-Key"
    )
):
    password = os.getenv("ADMIN_PASSWORD", "")

    if not password:
        raise HTTPException(
            status_code=503,
            detail="Administrator password is not configured."
        )

    if not x_admin_key or not secrets.compare_digest(
        x_admin_key,
        password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid administrator password."
        )

    return True


@router.post("/verify")
def verify_credentials(
    authenticated: bool = Depends(verify_admin)
):
    return {
        "authenticated": True,
        "message": "Administrator credentials accepted."
    }


@router.post("/run-daily")
def run_daily(
    authenticated: bool = Depends(verify_admin)
):
    try:
        return generate_daily_recommendation()
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Daily analysis failed: {str(error)}"
        )

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from app.db import get_session
from app.services import tweet_stats_service
from app.services.x_service import XNotConfiguredError, XPublishError

router = APIRouter(prefix="/api/stats", tags=["stats"])

Days = Query(default=30, ge=1, le=365)


@router.get("/summary")
def stats_summary(days: int = Days, session: Session = Depends(get_session)) -> dict:
    return tweet_stats_service.summary(session, days=days)


@router.post("/refresh")
def stats_refresh(days: int = Days, session: Session = Depends(get_session)) -> dict:
    try:
        return tweet_stats_service.refresh_metrics(session, days=days)
    except XNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except XPublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from sqlmodel import Session

from app.db import get_session
from app.services import tweet_stats_service, x_csv_import
from app.services.x_service import XNotConfiguredError, XPublishError

router = APIRouter(prefix="/api/stats", tags=["stats"])

Days = Query(default=30, ge=1, le=365)
MAX_CSV_BYTES = 5 * 1024 * 1024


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


@router.post("/import-csv")
async def stats_import_csv(
    file: UploadFile, include_external: bool = Form(default=True), session: Session = Depends(get_session)
) -> dict:
    data = await file.read(MAX_CSV_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(data) > MAX_CSV_BYTES:
        raise HTTPException(status_code=400, detail="El CSV supera el límite de 5 MB.")
    try:
        result = x_csv_import.import_csv(session, data, include_external=include_external)
    except x_csv_import.CsvImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return vars(result)

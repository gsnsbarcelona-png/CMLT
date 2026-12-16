from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.routers.generate._shared import GenerateResult, _result
from app.services import char_count
from app.services.lolesports_service import (
    LEAGUE_IDS,
    LoLEsportsError,
    closing_tags,
    fetch_upcoming_matches,
    format_schedule_thread,
    format_schedule_tweet,
)

router = APIRouter()


class CalendarGenerateRequest(BaseModel):
    leagues: list[str]


class CalendarGenerateResult(GenerateResult):
    # Solo con contenido si el calendario no cabe en un tweet: entonces
    # `content` va recortado y `thread` trae todos los partidos.
    thread: list[str] = []


@router.post("/calendar")
def generate_calendar(payload: CalendarGenerateRequest) -> CalendarGenerateResult:
    leagues = [league.strip().lower() for league in payload.leagues if league.strip()]
    if not leagues:
        raise HTTPException(status_code=400, detail="Elige al menos una liga (LES, LEC o EMEA Masters).")
    unknown = [league for league in leagues if league not in LEAGUE_IDS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Liga no reconocida: {', '.join(unknown)}.")

    try:
        matches = fetch_upcoming_matches(leagues)
    except LoLEsportsError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    closing = closing_tags(leagues)
    content = f"{format_schedule_tweet(matches, leagues)}\n\n{closing}"
    if char_count.count_chars(content) <= char_count.TWEET_CHAR_LIMIT:
        return CalendarGenerateResult(**_result(content).model_dump())

    # Semana cargada (varias jornadas): tweet recortado + hilo completo.
    budget = char_count.TWEET_CHAR_LIMIT - char_count.count_chars(closing) - 2
    trimmed = f"{format_schedule_tweet(matches, leagues, max_chars=budget)}\n\n{closing}"
    return CalendarGenerateResult(
        **_result(trimmed).model_dump(), thread=format_schedule_thread(matches, leagues, closing)
    )

"""Hilo "Conoce al equipo" (ver services/team_intro_service.py)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.routers.generate._shared import GenerateResult, _result
from app.services.lolesports_service import LoLEsportsError, TeamRosterNotFoundError, list_league_teams
from app.services.team_intro_service import build_team_intro, format_team_intro_thread

router = APIRouter()

LEAGUES = ("les", "lec")


class TeamIntroRequest(BaseModel):
    team: str = Field(min_length=1, max_length=60)
    league: str = "les"
    # Handles de la plantilla confirmada (opcional): por si LoL Esports aun
    # no ha actualizado el roster cuando se anuncia el equipo.
    lineup: list[str] = Field(default_factory=list, max_length=10)


class TeamIntroResult(GenerateResult):
    thread: list[str] = []
    warnings: list[str] = []
    sources: list[str] = []


@router.get("/team-intro/teams")
def team_intro_teams(league: str = "les") -> list[str]:
    if league not in LEAGUES:
        raise HTTPException(status_code=400, detail="Liga no reconocida (LES o LEC).")
    try:
        return list_league_teams(league)
    except LoLEsportsError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/team-intro")
def generate_team_intro(payload: TeamIntroRequest) -> TeamIntroResult:
    if payload.league not in LEAGUES:
        raise HTTPException(status_code=400, detail="Liga no reconocida (LES o LEC).")
    lineup = [h.strip() for h in payload.lineup if h.strip()]
    try:
        intro = build_team_intro(payload.team, payload.league, lineup=lineup or None)
    except TeamRosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LoLEsportsError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not intro.players:
        raise HTTPException(status_code=404, detail=" ".join(intro.warnings) or "No hay plantilla para este equipo.")

    thread = format_team_intro_thread(intro)
    base = _result(thread[0], suggested_teams=[intro.team_name])
    return TeamIntroResult(**base.model_dump(), thread=thread, warnings=intro.warnings, sources=intro.sources)

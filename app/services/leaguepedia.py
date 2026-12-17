"""Cliente minimo de Leaguepedia (API Cargo de lol.fandom.com) para el hilo
"Conoce al equipo": perfil de jugadores (nombre real, pais, fecha de
nacimiento, rol), trayectoria (tabla Tenures), titulos (TournamentResults) y
staff tecnico (Players con rol de coach).

Tablas y campos confirmados contra la API real (action=cargofields):
- Players: ID, OverviewPage, Name, Country, Birthdate, Role, Team, IsRetired
- PlayerRedirects: AllName, OverviewPage (resuelve alias / mayusculas)
- Tenures: Player, Team, DateJoin, DateLeave, IsCurrent
- TournamentPlayers (Player, PageAndTeam) + TournamentResults (Event, Place,
  Date, Showmatch, PageAndTeam)
- Teams: Name, Short, Region, IsDisbanded

Los datos de Leaguepedia son CC BY-SA (wiki comunitaria): se citan como
fuente en la interfaz. Cache en memoria de 1 h para no repetir consultas.
"""

import html
import logging
import time
from dataclasses import dataclass, field
from datetime import date

import httpx

from app.services.lolesports_service import normalize_team_name

logger = logging.getLogger(__name__)

API_URL = "https://lol.fandom.com/api.php"
# Fandom pide un User-Agent descriptivo para clientes automaticos.
HEADERS = {"User-Agent": "TweetAutomation/1.0 (generador de tweets de LoL esports; uso no comercial)"}
_CACHE_TTL_SECONDS = 3600
_cache: dict[tuple, tuple[float, list[dict]]] = {}

# Un fichaje cuenta como "nuevo" si su etapa actual en el equipo empezo hace
# menos de esto (y no es una renovacion pegada a una etapa anterior).
NEW_SIGNING_DAYS = 150

STAFF_ROLES = ("Head Coach", "Coach", "Assistant Coach", "Strategic Coach", "Positional Coach", "Analyst")
ROLE_TO_LOLESPORTS = {"top": "top", "jungle": "jungle", "mid": "mid", "bot": "bottom", "support": "support"}

COUNTRIES_ES = {
    "Spain": ("🇪🇸", "España"),
    "Portugal": ("🇵🇹", "Portugal"),
    "France": ("🇫🇷", "Francia"),
    "Germany": ("🇩🇪", "Alemania"),
    "Italy": ("🇮🇹", "Italia"),
    "Poland": ("🇵🇱", "Polonia"),
    "Turkey": ("🇹🇷", "Turquía"),
    "Greece": ("🇬🇷", "Grecia"),
    "Czech Republic": ("🇨🇿", "Chequia"),
    "Czechia": ("🇨🇿", "Chequia"),
    "Slovakia": ("🇸🇰", "Eslovaquia"),
    "Belgium": ("🇧🇪", "Bélgica"),
    "Netherlands": ("🇳🇱", "Países Bajos"),
    "Denmark": ("🇩🇰", "Dinamarca"),
    "Sweden": ("🇸🇪", "Suecia"),
    "Norway": ("🇳🇴", "Noruega"),
    "Finland": ("🇫🇮", "Finlandia"),
    "United Kingdom": ("🇬🇧", "Reino Unido"),
    "Ireland": ("🇮🇪", "Irlanda"),
    "Switzerland": ("🇨🇭", "Suiza"),
    "Austria": ("🇦🇹", "Austria"),
    "Hungary": ("🇭🇺", "Hungría"),
    "Romania": ("🇷🇴", "Rumanía"),
    "Bulgaria": ("🇧🇬", "Bulgaria"),
    "Serbia": ("🇷🇸", "Serbia"),
    "Croatia": ("🇭🇷", "Croacia"),
    "Slovenia": ("🇸🇮", "Eslovenia"),
    "Bosnia and Herzegovina": ("🇧🇦", "Bosnia"),
    "Lithuania": ("🇱🇹", "Lituania"),
    "Latvia": ("🇱🇻", "Letonia"),
    "Estonia": ("🇪🇪", "Estonia"),
    "Ukraine": ("🇺🇦", "Ucrania"),
    "Russia": ("🇷🇺", "Rusia"),
    "Israel": ("🇮🇱", "Israel"),
    "Morocco": ("🇲🇦", "Marruecos"),
    "Algeria": ("🇩🇿", "Argelia"),
    "Tunisia": ("🇹🇳", "Túnez"),
    "Egypt": ("🇪🇬", "Egipto"),
    "South Korea": ("🇰🇷", "Corea del Sur"),
    "Korea": ("🇰🇷", "Corea del Sur"),
    "China": ("🇨🇳", "China"),
    "Taiwan": ("🇹🇼", "Taiwán"),
    "Japan": ("🇯🇵", "Japón"),
    "Vietnam": ("🇻🇳", "Vietnam"),
    "United States": ("🇺🇸", "EE. UU."),
    "Canada": ("🇨🇦", "Canadá"),
    "Mexico": ("🇲🇽", "México"),
    "Argentina": ("🇦🇷", "Argentina"),
    "Brazil": ("🇧🇷", "Brasil"),
    "Chile": ("🇨🇱", "Chile"),
    "Colombia": ("🇨🇴", "Colombia"),
    "Peru": ("🇵🇪", "Perú"),
    "Venezuela": ("🇻🇪", "Venezuela"),
    "Uruguay": ("🇺🇾", "Uruguay"),
    "Australia": ("🇦🇺", "Australia"),
}


class LeaguepediaError(Exception):
    pass


@dataclass(frozen=True)
class Title:
    """Un titulo ganado. `event` sin el sufijo " Playoffs" ("LES 2026 Summer");
    `team` vacio si lo gano con el mismo equipo del hilo."""

    event: str
    team: str = ""


@dataclass
class PlayerProfile:
    page: str  # OverviewPage de Leaguepedia
    real_name: str = ""
    country: str = ""
    birthdate: date | None = None
    role: str = ""  # en formato lolesports: top/jungle/mid/bottom/support (o "" si no es jugador)
    team: str = ""  # equipo actual segun Leaguepedia
    previous_teams: list[str] = field(default_factory=list)
    achievements: list["Title"] = field(default_factory=list)
    is_new_to_team: bool | None = None


@dataclass
class StaffProfile:
    handle: str
    role: str
    real_name: str = ""
    country: str = ""


def country_label(country: str) -> str:
    if not country:
        return ""
    flag, name = COUNTRIES_ES.get(country, ("", country))
    return f"{flag} {name}".strip()


def _clean(value: str | None) -> str:
    return " ".join(html.unescape(value or "").replace("\xa0", " ").split())


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _in(values: list[str]) -> str:
    return "(" + ",".join(_quote(v) for v in values) + ")"


def _query(**params: str) -> list[dict]:
    key = tuple(sorted(params.items()))
    now = time.monotonic()
    cached = _cache.get(key)
    if cached is not None and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    try:
        response = httpx.get(
            API_URL,
            params={"action": "cargoquery", "format": "json", "limit": "500", **params},
            headers=HEADERS,
            timeout=15.0,
        )
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise LeaguepediaError("No se pudo consultar Leaguepedia.") from exc
    if "error" in body:
        logger.warning("Leaguepedia error: %s", body["error"])
        raise LeaguepediaError("Leaguepedia rechazó la consulta.")
    rows = [item.get("title", {}) for item in body.get("cargoquery", [])]
    _cache[key] = (now, rows)
    return rows


def resolve_team_name(lolesports_name: str, code: str = "") -> str:
    """Nombre del equipo en Leaguepedia ("UCAM Esports Club" de LoL Esports
    es "UCAM Esports" alli). Por siglas entre equipos activos y, si hay
    varios, el de nombre mas parecido. Si no lo encuentra, el mismo nombre."""
    wanted = normalize_team_name(lolesports_name)
    where = "Teams.IsDisbanded='0' AND "
    where += f"(Teams.Short={_quote(code)} OR Teams.Name={_quote(lolesports_name)})" if code else f"Teams.Name={_quote(lolesports_name)}"
    rows = _query(tables="Teams", fields="Name,Short,Region", where=where)
    if not rows:
        return lolesports_name

    def score(row: dict) -> tuple[int, int]:
        name = normalize_team_name(_clean(row.get("Name")))
        exact = int(name == wanted)
        overlap = len(set(name.split()) & set(wanted.split()))
        return (exact, overlap)

    return _clean(max(rows, key=score).get("Name")) or lolesports_name


def _resolve_pages(handles: list[str]) -> dict[str, str]:
    """handle (minusculas) -> OverviewPage, via PlayerRedirects (alias)."""
    if not handles:
        return {}
    rows = _query(tables="PlayerRedirects", fields="AllName,OverviewPage", where=f"PlayerRedirects.AllName IN {_in(handles)}")
    pages: dict[str, str] = {}
    for row in rows:
        name, page = _clean(row.get("AllName")).lower(), _clean(row.get("OverviewPage"))
        if name and page:
            pages.setdefault(name, page)
    return pages


def fetch_player_profiles(handles: list[str], team_name: str, today: date | None = None) -> dict[str, PlayerProfile]:
    """Perfiles por handle (en minusculas). Los handles que Leaguepedia no
    conoce simplemente no aparecen."""
    today = today or date.today()
    pages = _resolve_pages(handles)
    if not pages:
        return {}
    page_list = sorted(set(pages.values()))
    players = _query(
        tables="Players",
        fields="OverviewPage,Name,Country,Birthdate,Role,Team",
        where=f"Players.OverviewPage IN {_in(page_list)}",
    )
    tenures = _query(
        tables="Tenures",
        fields="Player,Team,DateJoin,DateLeave,IsCurrent",
        where=f"Tenures.Player IN {_in(page_list)}",
        order_by="Tenures.DateJoin DESC",
    )
    titles = _query(
        tables="TournamentPlayers=TP,TournamentResults=TR",
        join_on="TP.PageAndTeam=TR.PageAndTeam",
        fields="TP.Player=Player,TR.Event=Event,TR.Date=Date,TP.Team=Team",
        where=f"TP.Player IN {_in(page_list)} AND TR.Place='1' AND (TR.Showmatch IS NULL OR TR.Showmatch != '1')",
        order_by="TR.Date DESC",
    )

    by_page: dict[str, PlayerProfile] = {}
    for row in players:
        page = _clean(row.get("OverviewPage"))
        by_page[page] = PlayerProfile(
            page=page,
            real_name=_clean(row.get("Name")),
            country=_clean(row.get("Country")),
            birthdate=_parse_date(row.get("Birthdate")),
            role=ROLE_TO_LOLESPORTS.get(_clean(row.get("Role")).lower(), ""),
            team=_clean(row.get("Team")),
        )

    target = normalize_team_name(team_name)
    for page, profile in by_page.items():
        own = [t for t in tenures if _clean(t.get("Player")) == page]
        previous: list[str] = []
        for t in own:
            team = _clean(t.get("Team"))
            if not team or normalize_team_name(team) == target or "National Team" in team:
                continue
            if team not in previous:
                previous.append(team)
        profile.previous_teams = previous

        here = [t for t in own if normalize_team_name(_clean(t.get("Team"))) == target]
        current = next((t for t in here if _clean(t.get("IsCurrent")) == "1"), None)
        if current is not None:
            joined = _parse_date(current.get("DateJoin"))
            # Renovacion: otra etapa en el mismo equipo que acaba justo cuando empieza esta.
            renewal = any(
                (left := _parse_date(t.get("DateLeave"))) and joined and abs((joined - left).days) <= 15
                for t in here
                if t is not current
            )
            if joined is not None:
                profile.is_new_to_team = (today - joined).days <= NEW_SIGNING_DAYS and not renewal
        elif not here and normalize_team_name(profile.team) != target:
            # El roster oficial ya lo tiene aqui pero Leaguepedia aun lo da en
            # su equipo anterior (o sin equipo): es un fichaje recien llegado.
            profile.is_new_to_team = True

        wins: list[Title] = []
        seen: set[str] = set()
        for row in titles:
            if _clean(row.get("Player")) != page:
                continue
            event = _clean(row.get("Event"))
            low = event.lower()
            # Fuera clasificatorios, benefico y exhibiciones: no son titulos.
            if not event or any(w in low for w in ("charity", "showmatch", "qualifier", "all-star")):
                continue
            # "Liga X Spring" y "Liga X Spring Playoffs" son el mismo titulo.
            base = event.removesuffix(" Playoffs")
            if base in seen:
                continue
            seen.add(base)
            team = _clean(row.get("Team"))
            # El equipo solo se nombra si es otro: "con X" del mismo equipo es ruido.
            same = normalize_team_name(team) == target
            wins.append(Title(base, "" if same else team))
        profile.achievements = wins

    return {handle: by_page[page] for handle, page in pages.items() if page in by_page}


def fetch_team_staff(team_name: str) -> list[StaffProfile]:
    rows = _query(
        tables="Players",
        fields="ID,Name,Country,Role",
        where=f"Players.Team={_quote(team_name)} AND Players.Role IN {_in(list(STAFF_ROLES))}",
    )
    order = {r: i for i, r in enumerate(STAFF_ROLES)}
    staff = [
        StaffProfile(
            handle=_clean(r.get("ID")),
            role=_clean(r.get("Role")),
            real_name=_clean(r.get("Name")),
            country=_clean(r.get("Country")),
        )
        for r in rows
        if _clean(r.get("ID"))
    ]
    return sorted(staff, key=lambda s: order.get(s.role, len(order)))


def fetch_team_players(team_name: str) -> list[tuple[str, str]]:
    """(handle, rol lolesports) de los jugadores que Leaguepedia da como
    actuales del equipo: respaldo si LoL Esports aun no tiene el roster."""
    rows = _query(
        tables="Players",
        fields="ID,Role",
        where=f"Players.Team={_quote(team_name)} AND Players.IsRetired='0'",
    )
    return [
        (_clean(r.get("ID")), ROLE_TO_LOLESPORTS[_clean(r.get("Role")).lower()])
        for r in rows
        if _clean(r.get("Role")).lower() in ROLE_TO_LOLESPORTS and _clean(r.get("ID"))
    ]

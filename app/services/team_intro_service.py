"""Hilo "Conoce a <equipo>": presentacion de la plantilla de un equipo al
empezar la temporada (top, jungla, mid, ADC, support y staff tecnico), con
quien es cada uno, de donde es y que ha hecho.

Fuentes, solo datos reales (nunca se inventa nada; lo que falta se omite):
- Plantilla y nombre real: API oficial de LoL Esports (getTeams), la misma que
  usa el resto de la app, asi que sigue los cambios de roster oficiales.
- Pais, edad, trayectoria, titulos y staff: Leaguepedia (wiki comunitaria,
  API Cargo de lol.fandom.com). Es best-effort: si Leaguepedia falla o no
  tiene al jugador, el hilo sale igual con lo que haya de LoL Esports.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date

from app.config import settings
from app.services import char_count, leaguepedia
from app.services.golgg.candidates import get_team_handles
from app.services.lolesports_service import (
    LEAGUE_HANDLE_SETTINGS,
    LEAGUE_HASHTAGS,
    find_team,
    normalize_team_name,
)

logger = logging.getLogger(__name__)

TWEET_LIMIT = char_count.TWEET_CHAR_LIMIT

# Orden del hilo y como se nombra cada rol (getTeams usa "bottom" para el ADC).
ROLE_ORDER = ("top", "jungle", "mid", "bottom", "support")
ROLE_LABELS = {
    "top": ("🛡️", "TOP"),
    "jungle": ("🌲", "JUNGLA"),
    "mid": ("🔮", "MID"),
    "bottom": ("🏹", "ADC"),
    "support": ("💫", "SUPPORT"),
}

MAX_PREVIOUS_TEAMS = 4
MAX_ACHIEVEMENTS = 3


@dataclass
class PlayerIntro:
    handle: str
    role: str
    real_name: str = ""
    country: str = ""  # nombre en espanol, con bandera si se conoce
    age: int | None = None
    previous_teams: list[str] = field(default_factory=list)  # de mas reciente a mas antiguo
    achievements: list[str] = field(default_factory=list)
    is_new: bool | None = None  # None = no se sabe (sin datos de Leaguepedia)


@dataclass
class StaffIntro:
    handle: str
    role: str  # "Head Coach", "Coach", "Assistant Coach"...
    real_name: str = ""
    country: str = ""


@dataclass
class TeamIntro:
    team_name: str
    team_code: str
    league_slug: str
    players: list[PlayerIntro]
    staff: list[StaffIntro]
    sources: list[str]
    warnings: list[str] = field(default_factory=list)


def _age(birthdate: date | None, today: date) -> int | None:
    if birthdate is None:
        return None
    years = today.year - birthdate.year - ((today.month, today.day) < (birthdate.month, birthdate.day))
    return years if 14 <= years <= 60 else None


def _official_roster(team: dict) -> list[tuple[str, str, str]]:
    """(handle, rol o "", nombre real) de getTeams. El rol a veces viene como
    "none" (suplentes o datos sin rellenar): se completa luego con Leaguepedia."""
    out = []
    for p in team.get("players") or []:
        handle = (p.get("summonerName") or "").strip()
        if not handle:
            continue
        role = (p.get("role") or "").lower()
        real = " ".join(x.strip() for x in (p.get("firstName") or "", p.get("lastName") or "") if x and x.strip())
        out.append((handle, role if role in ROLE_ORDER else "", real))
    return out


def build_team_intro(
    team_name: str,
    league_slug: str = "les",
    lineup: list[str] | None = None,
    today: date | None = None,
) -> TeamIntro:
    """Junta plantilla + perfiles. `lineup` (opcional) son los handles de la
    plantilla confirmada, por si LoL Esports aun no la ha actualizado; si no,
    se usa la oficial. Levanta TeamRosterNotFoundError / LoLEsportsError si el
    equipo no existe o la API oficial falla; Leaguepedia nunca tumba el hilo."""
    today = today or date.today()
    team = find_team(team_name, league_slug)
    official_name = team.get("name") or team_name
    sources = ["LoL Esports"]
    warnings: list[str] = []

    official = _official_roster(team)
    if lineup:
        by_handle = {h.lower(): (h, r, n) for h, r, n in official}
        entries = [by_handle.get(h.strip().lower(), (h.strip(), "", "")) for h in lineup if h.strip()]
    else:
        entries = official

    lp_name = official_name
    profiles: dict[str, leaguepedia.PlayerProfile] = {}
    staff: list[StaffIntro] = []
    try:
        lp_name = leaguepedia.resolve_team_name(official_name, team.get("code") or "")
        profiles = leaguepedia.fetch_player_profiles([h for h, _, _ in entries], lp_name, today=today)
        staff = [
            StaffIntro(handle=s.handle, role=s.role, real_name=s.real_name, country=leaguepedia.country_label(s.country))
            for s in leaguepedia.fetch_team_staff(lp_name)
        ]
        sources.append("Leaguepedia")
    except leaguepedia.LeaguepediaError as exc:
        logger.warning("Leaguepedia no disponible para %s: %s", official_name, exc)
        warnings.append(
            "Leaguepedia no respondió: el hilo solo lleva plantilla y nombres reales (sin país, trayectoria ni staff)."
        )

    roster: list[PlayerIntro] = []
    without_role: list[str] = []
    for handle, role, real in entries:
        profile = profiles.get(handle.lower())
        role = role or (profile.role if profile else "")
        if role not in ROLE_ORDER:
            without_role.append(handle)
            continue
        player = PlayerIntro(handle=handle, role=role, real_name=real)
        if profile is not None:
            # El nombre de Leaguepedia es mas fiable (LoL Esports a veces cruza nombre y apellido).
            player.real_name = profile.real_name or real
            player.country = leaguepedia.country_label(profile.country)
            player.age = _age(profile.birthdate, today)
            player.previous_teams = [
                t for t in profile.previous_teams if normalize_team_name(t) != normalize_team_name(lp_name)
            ][:MAX_PREVIOUS_TEAMS]
            player.achievements = group_titles(profile.achievements)[:MAX_ACHIEVEMENTS]
            player.is_new = profile.is_new_to_team
        roster.append(player)
    roster.sort(key=lambda pl: ROLE_ORDER.index(pl.role))

    for role in ROLE_ORDER:
        same_role = [p.handle for p in roster if p.role == role]
        if len(same_role) > 1:
            warnings.append(
                f"Hay {len(same_role)} jugadores en {ROLE_LABELS[role][1]} ({', '.join(same_role)}): "
                "si no son todos titulares, indica la plantilla confirmada."
            )
    if without_role:
        warnings.append(f"Sin rol conocido (no salen en el hilo): {', '.join(without_role)}.")
    if not roster:
        warnings.append("No hay plantilla con roles para este equipo todavía: escríbela en «Plantilla confirmada».")
    return TeamIntro(
        team_name=official_name,
        team_code=team.get("code") or "",
        league_slug=league_slug,
        players=roster,
        staff=staff,
        sources=sources,
        warnings=warnings,
    )


# --- Formato del hilo -------------------------------------------------------
def _fit(lines: list[str]) -> str:
    """Une lineas y, si se pasa de 280, recorta las ultimas (trayectoria y
    logros) en vez de partir el tweet."""
    text = "\n".join(line for line in lines if line is not None)
    while char_count.count_chars(text) > TWEET_LIMIT and len(lines) > 2:
        last = lines[-1]
        budget = TWEET_LIMIT - char_count.count_chars("\n".join(lines[:-1])) - 1
        if budget > 20:
            lines = [*lines[:-1], char_count.truncate(last, budget)]
        else:
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


SPLIT_ORDER = {"Winter": 0, "Spring": 1, "Summer": 2}
SPLIT_EVENT_RE = re.compile(r"^(?P<series>.+?) (?P<year>(?:19|20)\d{2}) (?P<split>Winter|Spring|Summer)$", re.I)
STREAK_WORDS = {2: "Doblete", 3: "Triplete"}


def _join_es(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def group_titles(titles: list[leaguepedia.Title]) -> list[str]:
    """Agrupa los splits de una misma competicion, año y equipo:
    Winter, Spring y Summer de "Rift Legends 2025" con Zero Tenacity salen
    como "Triplete en Rift Legends 2025 (Winter, Spring y Summer) con Zero
    Tenacity" en vez de tres titulos que no caben en el tweet. Mantiene el
    orden (mas reciente primero) por la primera aparicion de cada grupo."""
    groups: dict[tuple[str, str, str], list[str]] = {}
    for title in titles:
        match = SPLIT_EVENT_RE.match(title.event)
        if match:
            key = (match["series"], match["year"], title.team)
            split = match["split"].title()
        else:
            key, split = (title.event, "", title.team), ""
        splits = groups.setdefault(key, [])
        if split and split not in splits:
            splits.append(split)

    result = []
    for (series, year, team), splits in groups.items():
        if not year:
            result.append(series + (f" ({team})" if team else ""))
        elif len(splits) == 1:
            result.append(f"{series} {year} {splits[0]}" + (f" ({team})" if team else ""))
        else:
            ordered = sorted(splits, key=SPLIT_ORDER.__getitem__)
            word = STREAK_WORDS.get(len(ordered), f"{len(ordered)} títulos")
            result.append(f"{word} en {series} {year} ({_join_es(ordered)})" + (f" con {team}" if team else ""))
    return result


def _titles_line(achievements: list[str]) -> str:
    if len(achievements) == 1:
        streak = achievements[0].startswith((*STREAK_WORDS.values(),)) or achievements[0][:1].isdigit()
        return ("🏆 " if streak else "🏆 Título: ") + achievements[0]
    return "🏆 Títulos: " + " · ".join(achievements)


def _player_tweet(p: PlayerIntro, index: int, total: int) -> str:
    emoji, label = ROLE_LABELS[p.role]
    head = f"{emoji} {label}: {p.handle}"
    if p.is_new:
        head += " (nuevo)"
    lines = [f"{head} ({index}/{total})", ""]
    who = [x for x in (p.real_name, p.country, f"{p.age} años" if p.age else "") if x]
    if who:
        lines.append("👤 " + " · ".join(who))
    if p.previous_teams:
        lines.append("📍 Viene de: " + " → ".join(p.previous_teams))
    if p.achievements:
        # Titulos enteros, de mas reciente a mas antiguo, solo los que quepan:
        # mejor omitir uno viejo que cortar otro a medias con "…".
        for keep in range(len(p.achievements), 0, -1):
            candidate = "\n".join([*lines, _titles_line(p.achievements[:keep])])
            if char_count.count_chars(candidate) <= char_count.TWEET_CHAR_LIMIT or keep == 1:
                lines.append(_titles_line(p.achievements[:keep]))
                break
    if len(lines) == 2:
        lines.append("Sin más datos públicos verificados todavía.")
    return _fit(lines)


def _staff_tweet(staff: list[StaffIntro], index: int, total: int) -> str:
    lines = [f"🧠 STAFF TÉCNICO ({index}/{total})", ""]
    for s in staff:
        extra = " · ".join(x for x in (s.real_name, s.country) if x)
        lines.append(f"• {s.role}: {s.handle}" + (f" ({extra})" if extra else ""))
    return _fit(lines)


def _team_handle(team_name: str) -> str:
    wanted = normalize_team_name(team_name)
    for name, handle in get_team_handles().items():
        n = normalize_team_name(name)
        if n == wanted or n in wanted or wanted in n:
            return handle
    return ""


def _closing(intro: TeamIntro) -> str:
    handle = _team_handle(intro.team_name)
    league = LEAGUE_HANDLE_SETTINGS.get(intro.league_slug, lambda: "")()
    tags = [handle, league, f"#{LEAGUE_HASHTAGS.get(intro.league_slug, '')}" if intro.league_slug in LEAGUE_HASHTAGS else ""]
    return " ".join(t for t in [*tags, *settings.custom_hashtag_list] if t)


def format_team_intro_thread(intro: TeamIntro) -> list[str]:
    has_staff = bool(intro.staff)
    total = 1 + len(intro.players) + (1 if has_staff else 0) + 1
    lineup = " · ".join(f"{ROLE_LABELS[p.role][1]} {p.handle}" for p in intro.players)
    new_count = sum(1 for p in intro.players if p.is_new)
    first = [f"🔎 CONOCE A {intro.team_name.upper()} (1/{total})", ""]
    if lineup:
        first.append(f"Así llega la plantilla: {lineup}.")
    if new_count:
        first.append(f"{new_count} {'cara nueva' if new_count == 1 else 'caras nuevas'} en el equipo.")
    first.append("")
    first.append("Os los presentamos uno a uno 🧵👇")
    tweets = [_fit(first)]

    for i, p in enumerate(intro.players, start=2):
        tweets.append(_player_tweet(p, i, total))
    if has_staff:
        tweets.append(_staff_tweet(intro.staff, len(tweets) + 1, total))

    closing = _closing(intro)
    last = [f"¿Qué esperáis de {intro.team_name} esta temporada? 👀 ({total}/{total})"]
    if closing:
        last += ["", closing]
    tweets.append(_fit(last))
    return tweets

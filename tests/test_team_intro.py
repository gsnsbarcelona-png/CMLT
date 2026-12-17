from datetime import date

import pytest

from app.services import char_count, leaguepedia, team_intro_service

TODAY = date(2026, 12, 16)

TEAM = {
    "name": "UCAM Esports Club",
    "code": "UCAM",
    "players": [
        {"summonerName": "Kozi", "firstName": "Jarosław", "lastName": "Marchewka", "role": "top"},
        {"summonerName": "Shift", "firstName": "Bąk", "lastName": "Marcel", "role": "jungle"},  # cruzado en la API
        {"summonerName": "Wolorz", "firstName": "Krzysztof", "lastName": "Kasprzak", "role": "mid"},
        {"summonerName": "ANDARIEL", "firstName": "Mert", "lastName": "Kılıç", "role": "bottom"},
        {"summonerName": "Enoch", "firstName": "Dilan", "lastName": "Krnjak", "role": "none"},  # rol sin rellenar
        {"summonerName": "Fantasma", "firstName": "", "lastName": "", "role": "none"},
    ],
}


def _fake_query(**params):
    t = params["tables"]
    if t == "Teams":
        return [{"Name": "UCAM Esports", "Short": "UCAM"}, {"Name": "UCAM University Esports", "Short": "UCAM"}]
    if t == "PlayerRedirects":
        return [{"AllName": n, "OverviewPage": n} for n in ("Kozi", "Shift", "Wolorz", "ANDARIEL", "Enoch")]
    if t == "Players" and "OverviewPage IN" in params["where"]:
        return [
            {"OverviewPage": "Kozi", "Name": "Jarosław Marchewka", "Country": "Poland", "Birthdate": "2005-04-06", "Role": "Top", "Team": "UCAM Esports"},
            {"OverviewPage": "Shift", "Name": "Marcel Bąk", "Country": "Poland", "Birthdate": "2005-01-20", "Role": "Jungle", "Team": ""},
            {"OverviewPage": "Wolorz", "Name": "Krzysztof&nbsp;Kasprzak", "Country": "Poland", "Birthdate": "2006-12-31", "Role": "Mid", "Team": "Frites Esports Club"},
            {"OverviewPage": "ANDARIEL", "Name": "Mert Kılıç", "Country": "Turkey", "Birthdate": "2003-11-14", "Role": "Bot", "Team": "UCAM Esports"},
            {"OverviewPage": "Enoch", "Name": "Dilan Krnjak", "Country": "Croatia", "Birthdate": "", "Role": "Support", "Team": "The Secret Club"},
        ]
    if t == "Tenures":
        return [
            {"Player": "Kozi", "Team": "UCAM Esports", "DateJoin": "2025-11-01", "DateLeave": "", "IsCurrent": "1"},
            {"Player": "Kozi", "Team": "Zero Tenacity", "DateJoin": "2024-11-01", "DateLeave": "2025-11-01", "IsCurrent": "0"},
            {"Player": "ANDARIEL", "Team": "UCAM Esports", "DateJoin": "2026-11-20", "DateLeave": "", "IsCurrent": "1"},
            {"Player": "ANDARIEL", "Team": "UCAM Esports", "DateJoin": "2025-11-20", "DateLeave": "2026-11-15", "IsCurrent": "0"},
            {"Player": "Wolorz", "Team": "Frites Esports Club", "DateJoin": "2025-12-01", "DateLeave": "", "IsCurrent": "1"},
            {"Player": "Wolorz", "Team": "Turkey (National Team)", "DateJoin": "2024-01-01", "DateLeave": "2024-02-01", "IsCurrent": "0"},
        ]
    if t.startswith("TournamentPlayers"):
        return [
            {"Player": "Kozi", "Event": "Rift Legends 2025 Summer Playoffs", "Team": "Zero Tenacity"},
            {"Player": "Kozi", "Event": "Rift Legends 2025 Summer", "Team": "Zero Tenacity"},
            {"Player": "Kozi", "Event": "Random Qualifier 3", "Team": "Zero Tenacity"},
            {"Player": "Kozi", "Event": "LES 2026 Summer", "Team": "UCAM Esports"},
        ]
    if t == "Players":  # staff
        return [
            {"ID": "Gaio", "Name": "Ricardo Ferreira", "Country": "Portugal", "Role": "Assistant Coach"},
            {"ID": "Crusher", "Name": "Gonçalo Brandão", "Country": "Portugal", "Role": "Head Coach"},
        ]
    raise AssertionError(params)


@pytest.fixture()
def fake_sources(mocker):
    mocker.patch("app.services.team_intro_service.find_team", return_value=TEAM)
    return mocker.patch("app.services.leaguepedia._query", side_effect=_fake_query)


def test_builds_intro_with_real_data_only(fake_sources):
    intro = team_intro_service.build_team_intro("UCAM", today=TODAY)
    by = {p.handle: p for p in intro.players}

    assert [p.role for p in intro.players] == ["top", "jungle", "mid", "bottom", "support"]
    assert by["Shift"].real_name == "Marcel Bąk"  # el de Leaguepedia gana al cruzado
    assert by["Wolorz"].real_name == "Krzysztof Kasprzak"  # &nbsp; limpiado
    assert by["Kozi"].country == "🇵🇱 Polonia" and by["Kozi"].age == 21
    assert by["Enoch"].role == "support" and by["Enoch"].age is None  # rol de Leaguepedia, sin fecha
    assert by["Kozi"].previous_teams == ["Zero Tenacity"]
    assert by["Wolorz"].previous_teams == ["Frites Esports Club"]  # seleccion nacional fuera
    # titulos: sin clasificatorios, "Playoffs" deduplicado, equipo propio sin "(...)"
    assert by["Kozi"].achievements == ["Rift Legends 2025 Summer (Zero Tenacity)", "LES 2026 Summer"]
    # nuevos: Wolorz/Shift/Enoch aun figuran en otro equipo; ANDARIEL renovo; Kozi lleva >150 dias
    assert {h for h, p in by.items() if p.is_new} == {"Shift", "Wolorz", "Enoch"}
    assert by["ANDARIEL"].is_new is False and by["Kozi"].is_new is False
    assert [s.handle for s in intro.staff] == ["Crusher", "Gaio"]  # Head Coach primero
    assert any("Fantasma" in w for w in intro.warnings)


def test_thread_fits_and_has_all_sections(fake_sources):
    thread = team_intro_service.format_team_intro_thread(team_intro_service.build_team_intro("UCAM", today=TODAY))

    assert len(thread) == 8  # intro + 5 jugadores + staff + cierre
    assert all(char_count.count_chars(t) <= 280 for t in thread)
    assert "CONOCE A UCAM ESPORTS CLUB (1/8)" in thread[0] and "3 caras nuevas" in thread[0]
    assert thread[1].startswith("🛡️ TOP: Kozi (2/8)")
    assert "(nuevo)" in thread[3] and "Viene de: Frites Esports Club" in thread[3]
    assert "STAFF TÉCNICO" in thread[6] and "Head Coach: Crusher" in thread[6]
    assert "@LESESPORTS" in thread[-1]


def test_leaguepedia_down_still_gives_roster(mocker):
    mocker.patch("app.services.team_intro_service.find_team", return_value=TEAM)
    mocker.patch("app.services.leaguepedia._query", side_effect=leaguepedia.LeaguepediaError("caido"))

    intro = team_intro_service.build_team_intro("UCAM", today=TODAY)

    assert [p.handle for p in intro.players] == ["Kozi", "Shift", "Wolorz", "ANDARIEL"]  # sin rol: fuera
    assert intro.players[0].real_name == "Jarosław Marchewka" and intro.players[0].country == ""
    assert intro.staff == [] and any("Leaguepedia" in w for w in intro.warnings)


def test_manual_lineup_overrides_official_roster(fake_sources):
    intro = team_intro_service.build_team_intro("UCAM", lineup=["Kozi", "Enoch"], today=TODAY)
    assert [p.handle for p in intro.players] == ["Kozi", "Enoch"]


def test_long_player_tweet_is_trimmed_not_split():
    p = team_intro_service.PlayerIntro(
        handle="Largo", role="mid", real_name="Nombre Muy Largo De Verdad", country="🇪🇸 España", age=20,
        previous_teams=["Equipo Con Nombre Larguísimo Número " + str(i) for i in range(4)],
        achievements=["Campeonato Con Nombre Extremadamente Largo Edición " + str(i) for i in range(3)],
    )
    text = team_intro_service._player_tweet(p, 2, 8)
    assert char_count.count_chars(text) <= 280 and text.startswith("🔮 MID: Largo (2/8)")


def test_endpoint_returns_thread(client, fake_sources):
    body = client.post("/api/generate/team-intro", json={"team": "UCAM"}).json()
    assert body["within_limit"] and len(body["thread"]) == 8
    assert body["content"] == body["thread"][0] and body["sources"] == ["LoL Esports", "Leaguepedia"]


def test_endpoint_unknown_team_and_league(client, mocker):
    from app.services.lolesports_service import TeamRosterNotFoundError

    mocker.patch("app.services.team_intro_service.find_team", side_effect=TeamRosterNotFoundError("No existe"))
    assert client.post("/api/generate/team-intro", json={"team": "Nadie"}).status_code == 404
    assert client.post("/api/generate/team-intro", json={"team": "x", "league": "lck"}).status_code == 400


def test_group_titles_streaks_and_singles():
    T = leaguepedia.Title
    titles = [
        T("Rift Legends 2025 Summer", "Zero Tenacity"),
        T("Rift Legends 2025 Spring", "Zero Tenacity"),
        T("Rift Legends 2025 Winter", "Zero Tenacity"),
        T("LES 2026 Summer"),
        T("LES 2026 Spring"),
        T("Rift Legends 2024 Summer", "Otro Equipo"),
        T("EMEA Masters 2024"),
    ]
    assert team_intro_service.group_titles(titles) == [
        "Triplete en Rift Legends 2025 (Winter, Spring y Summer) con Zero Tenacity",
        "Doblete en LES 2026 (Spring y Summer)",
        "Rift Legends 2024 Summer (Otro Equipo)",
        "EMEA Masters 2024",
    ]


def test_titles_line_labels():
    line = team_intro_service._titles_line
    assert line(["Triplete en X 2025 (Winter, Spring y Summer)"]) == "🏆 Triplete en X 2025 (Winter, Spring y Summer)"
    assert line(["EBL 2026 Summer (The Secret Club)"]) == "🏆 Título: EBL 2026 Summer (The Secret Club)"
    assert line(["Doblete en LES 2026 (Spring y Summer)", "EMEA Masters 2024"]) == (
        "🏆 Títulos: Doblete en LES 2026 (Spring y Summer) · EMEA Masters 2024"
    )


def test_titles_that_do_not_fit_are_dropped_whole():
    p = team_intro_service.PlayerIntro(
        handle="Kozi", role="top", real_name="Jarosław Marchewka", country="🇵🇱 Polonia", age=21,
        previous_teams=["Zero Tenacity", "Rebels Gaming", "Back2TheGame"],
        achievements=[
            "Triplete en Rift Legends 2025 (Winter, Spring y Summer) con Zero Tenacity",
            "Z10 Scouting Grounds 1st Phase (Team Vil)",
            "Comic Con Baltics 2022 (Otro Equipo Con Nombre Largo)",
        ],
    )
    text = team_intro_service._player_tweet(p, 2, 8)
    assert char_count.count_chars(text) <= 280 and "…" not in text
    assert text.endswith("Z10 Scouting Grounds 1st Phase (Team Vil)") and "Comic Con" not in text


def _team(name, league="LEC", players=0, status="active"):
    return {"name": name, "status": status, "homeLeague": {"name": league},
            "players": [{"summonerName": f"p{i}"} for i in range(players)]}


def test_league_teams_skip_historic_ones(mocker):
    from app.services import lolesports_service as lol

    mocker.patch.object(lol, "_fetch_all_teams", return_value=[
        _team("Fnatic", players=6),
        _team("Team Heretics", players=1),  # plantilla aun sin cargar, pero juega en el calendario
        _team("Gambit Gaming"),  # historico: sin jugadores ni partidos
        _team("Lemondogs", players=1),
        _team("Los Ratones", players=5),  # "home league" LEC en la API, pero no la juega
        _team("KOI", players=5, status="archived"),
        _team("UCAM Esports Club", league="LES", players=5),
        _team("Equipo Nuevo", league="LES", players=5),  # LES: recien llegado sin partidos
        _team("Historico LES", league="LES", players=1),
    ])
    mocker.patch.object(lol, "_fetch_league_events", return_value=[
        {"match": {"teams": [{"name": "Fnatic"}, {"name": "Team Heretics"}, {"name": "UCAM Esports Club"}]}},
        {"type": "show"},
    ])
    assert lol.list_league_teams("lec") == ["Fnatic", "Team Heretics"]
    assert lol.list_league_teams("les") == ["Equipo Nuevo", "UCAM Esports Club"]


def test_league_teams_without_schedule_use_full_rosters(mocker):
    from app.services import lolesports_service as lol

    mocker.patch.object(lol, "_fetch_all_teams", return_value=[_team("Fnatic", players=6), _team("Gambit Gaming")])
    mocker.patch.object(lol, "_fetch_league_events", side_effect=lol.LoLEsportsError("caido"))
    assert lol.list_league_teams("lec") == ["Fnatic"]

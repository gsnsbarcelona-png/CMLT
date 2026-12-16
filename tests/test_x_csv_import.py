from datetime import datetime, timezone

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.models import Tweet
from app.services import tweet_stats_service, x_csv_import

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

OLD_EXPORT = (
    "Tweet id,Tweet permalink,Tweet text,time,impressions,engagements,engagement rate,retweets,replies,likes\n"
    '111,https://twitter.com/u/status/111,"Resultados LES 🔥",2026-12-10 20:15 +0000,1234.0,50.0,0.04,5.0,2.0,40.0\n'
    "222,https://twitter.com/u/status/222,Tweet hecho a mano,2026-12-11 09:00 +0000,800.0,10.0,0.01,1.0,0.0,9.0\n"
    "333,https://twitter.com/u/status/333,@otro gracias!,2026-12-11 10:00 +0000,50.0,1.0,0.02,0.0,0.0,1.0\n"
    ",,sin id,2026-12-11 10:00 +0000,5.0,0,0,0,0,0\n"
)

# Export nuevo, en espanol, con ; y solo fecha (sin hora).
NEW_EXPORT_ES = (
    "\ufeffID del post;Fecha;Texto del post;Enlace del post;Impresiones;Me gusta;Interacciones;"
    "Elementos guardados;Reposts;Respuestas\n"
    "111;Thu, Dec 10, 2026;Resultados LES 🔥;https://x.com/u/status/111;1.500;45;60;3;6;2\n"
    "444;Sat, Dec 12, 2026;Otro tweet a mano;https://x.com/u/status/444;2.000;20;25;1;2;1\n"
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Tweet(content="Resultados LES 🔥", status="published", source="results", tweet_id="111",
                    published_at=datetime(2026, 12, 10, 20, 15, tzinfo=timezone.utc)))
        s.commit()
        yield s


def _by_id(session):
    return {t.tweet_id: t for t in session.exec(select(Tweet))}


def test_old_export_updates_app_tweets_and_adds_external(session):
    r = x_csv_import.import_csv(session, OLD_EXPORT.encode(), now=NOW)

    assert (r.rows, r.updated, r.added, r.skipped_replies, r.skipped_invalid) == (4, 1, 1, 1, 1)
    tweets = _by_id(session)
    assert tweets["111"].impressions == 1234 and tweets["111"].likes == 40 and tweets["111"].source == "results"
    external = tweets["222"]
    assert external.source == "x-import" and external.status == "published"
    assert external.published_at.hour == 9 and not external.time_unknown and external.impressions == 800
    assert "333" not in tweets


def test_new_spanish_export_with_semicolons_and_date_only(session):
    x_csv_import.import_csv(session, OLD_EXPORT.encode(), now=NOW)
    r = x_csv_import.import_csv(session, NEW_EXPORT_ES.encode(), now=NOW)

    assert (r.updated, r.added, r.external_updated) == (1, 1, 0)
    tweets = _by_id(session)
    assert tweets["111"].impressions == 1500 and tweets["111"].bookmarks == 3 and tweets["111"].retweets == 6
    assert tweets["444"].time_unknown is True and tweets["444"].published_at.date().isoformat() == "2026-12-12"

    # Reimportar no duplica: actualiza los de fuera ya importados.
    again = x_csv_import.import_csv(session, NEW_EXPORT_ES.encode(), now=NOW)
    assert (again.added, again.external_updated) == (0, 1)
    assert len(_by_id(session)) == 3


def test_without_external_only_updates_app_tweets(session):
    r = x_csv_import.import_csv(session, OLD_EXPORT.encode(), include_external=False, now=NOW)
    assert (r.updated, r.added, r.skipped_external) == (1, 0, 1)
    assert set(_by_id(session)) == {"111"}


def test_id_from_permalink_when_no_id_column(session):
    csv_text = "Post Link,Impressions\nhttps://x.com/u/status/111,77\n"
    assert x_csv_import.import_csv(session, csv_text.encode(), now=NOW).updated == 1
    assert _by_id(session)["111"].impressions == 77


def test_rejects_other_csv(session):
    with pytest.raises(x_csv_import.CsvImportError, match="Columnas encontradas: nombre, edad"):
        x_csv_import.import_csv(session, b"nombre,edad\nana,3\n")


def test_hour_stats_skip_date_only_rows(session):
    x_csv_import.import_csv(session, NEW_EXPORT_ES.encode(), now=NOW)
    data = tweet_stats_service.summary(session, days=30, now=NOW)
    labels = {r["label"]: r["posts"] for r in data["by_source"]}
    assert labels == {"Resultados": 1, "Fuera de la app (CSV)": 1}
    assert sum(r["posts"] for r in data["by_hour"]) == 1  # solo el de la app, que si tiene hora
    assert sum(r["posts"] for r in data["by_weekday"]) == 2


@pytest.mark.parametrize("value, expected", [
    ("2026-12-10 20:15 +0000", (20, True)),
    ("2026-12-10T20:15:00.000Z", (20, True)),
    ("Thu, Dec 10, 2026", (0, False)),
    ("2026-12-10", (0, False)),
])
def test_parse_time(value, expected):
    parsed, has_time = x_csv_import.parse_time(value)
    assert (parsed.hour, has_time) == expected and parsed.tzinfo is not None


def test_import_endpoint_and_history_flag(client):
    r = client.post("/api/stats/import-csv", files={"file": ("x.csv", OLD_EXPORT.encode(), "text/csv")},
                    data={"include_external": "true"})
    assert r.status_code == 200 and r.json()["added"] == 2  # 111 y 222: en esta base no hay tweets de la app
    bad = client.post("/api/stats/import-csv", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert bad.status_code == 400 and "analytics de X" in bad.json()["detail"]
    empty = client.post("/api/stats/import-csv", files={"file": ("x.csv", b"", "text/csv")})
    assert empty.status_code == 400

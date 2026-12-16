from datetime import datetime, timedelta, timezone

import pytest
import tweepy
from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from app.models import Tweet
from app.services import tweet_stats_service, x_service

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    for name in ("x_api_key", "x_api_secret", "x_access_token", "x_access_token_secret"):
        monkeypatch.setattr(x_service.settings, name, "x")


def _add(session, tweet_id, source="calendar", hours_ago=24, **fields):
    tweet = Tweet(content=f"tweet {tweet_id}", status="published", source=source, tweet_id=tweet_id,
                  published_at=NOW - timedelta(hours=hours_ago), **fields)
    session.add(tweet)
    session.commit()
    session.refresh(tweet)
    return tweet


def _x_tweet(tweet_id, likes=0, impressions=0, retweets=0):
    return tweepy.Tweet({"id": tweet_id, "text": "t", "edit_history_tweet_ids": [tweet_id], "public_metrics": {
        "like_count": likes, "impression_count": impressions, "retweet_count": retweets,
        "reply_count": 0, "quote_count": 0, "bookmark_count": 0}})


def test_fetch_metrics_batches_by_100(mocker):
    calls = []

    def fake_get(self, ids, **kwargs):
        calls.append((list(ids), kwargs))
        return tweepy.Response(data=[_x_tweet(i, likes=1) for i in ids if i != "5"], includes={}, errors=[], meta={})

    mocker.patch("tweepy.Client.get_tweets", fake_get)
    result = x_service.fetch_metrics([str(i) for i in range(150)])

    assert [len(ids) for ids, _ in calls] == [100, 50]
    assert calls[0][1] == {"tweet_fields": ["public_metrics"], "user_auth": True}
    assert "5" not in result and result["7"]["likes"] == 1 and result["7"]["impressions"] == 0


@pytest.mark.parametrize("error, fragment", [
    (tweepy.errors.Forbidden, "plan"),
    (tweepy.errors.TooManyRequests, "Límite"),
    (tweepy.errors.Unauthorized, "credenciales"),
])
def test_fetch_metrics_errors_are_spanish(mocker, error, fragment):
    response = type("R", (), {"status_code": 403, "reason": "x", "json": lambda self: {}})()
    mocker.patch("tweepy.Client.get_tweets", side_effect=error(response))
    with pytest.raises(x_service.XPublishError, match=fragment):
        x_service.fetch_metrics(["1"])


def test_refresh_skips_recent_old_and_missing(session, mocker):
    fresh = _add(session, "1", metrics_updated_at=NOW - timedelta(minutes=10), likes=3)
    stale = _add(session, "2", metrics_updated_at=NOW - timedelta(hours=2))
    never = _add(session, "3")
    gone = _add(session, "4")
    _add(session, "5", hours_ago=24 * 40)  # fuera del periodo
    session.add(Tweet(content="borrador", status="draft"))
    session.commit()
    fetch = mocker.patch.object(x_service, "fetch_metrics", return_value={
        "2": {"likes": 10, "impressions": 500}, "3": {"likes": 2, "impressions": 100}})

    result = tweet_stats_service.refresh_metrics(session, days=30, now=NOW)

    assert sorted(fetch.call_args.args[0]) == ["2", "3", "4"]
    assert result == {"updated": 2, "skipped_recent": 1, "missing": 1}
    for t in (fresh, stale, never, gone):
        session.refresh(t)
    assert stale.likes == 10 and never.impressions == 100 and fresh.likes == 3
    assert gone.metrics_updated_at is None


def test_refresh_without_due_tweets_does_not_call_x(session, mocker):
    _add(session, "1", metrics_updated_at=NOW)
    fetch = mocker.patch.object(x_service, "fetch_metrics")
    assert tweet_stats_service.refresh_metrics(session, now=NOW)["updated"] == 0
    fetch.assert_not_called()


def test_summary_groups_posts_and_counts_thread_once(session):
    m = {"metrics_updated_at": NOW}
    # 20:00 UTC = 21:00 en Madrid (invierno). NOW es miercoles.
    head = _add(session, "1", source="results", hours_ago=16, impressions=1000, likes=40, retweets=10, **m)
    _add(session, "2", source="results", hours_ago=16, impressions=200, likes=5, reply_to=head.id, **m)
    _add(session, "3", source="calendar", hours_ago=26, impressions=400, likes=8, **m)
    _add(session, "4", source="calendar", hours_ago=50, impressions=200, likes=2, **m)
    _add(session, "5", source="duel")  # sin metricas

    data = tweet_stats_service.summary(session, days=30, now=NOW)

    assert data["published"] == 5 and data["measured"] == 4
    assert data["totals"]["impressions"] == 1800 and data["totals"]["engagements"] == 65
    assert data["totals"]["engagement_rate"] == round(100 * 65 / 1800, 2)
    by_source = {r["key"]: r for r in data["by_source"]}
    assert [r["key"] for r in data["by_source"]] == ["results", "calendar"]  # mejor media primero
    assert by_source["results"]["posts"] == 1 and by_source["results"]["avg_impressions"] == 1000
    assert by_source["results"]["label"] == "Resultados"
    assert by_source["calendar"]["avg_impressions"] == 300 and by_source["calendar"]["engagement_rate"] == 1.67
    assert [r["label"] for r in data["by_hour"]] == ["11:00", "21:00"]
    assert {r["label"] for r in data["by_weekday"]} == {"Lunes", "Martes"}
    assert data["top"][0]["tweet_id"] == "1" and data["top"][0]["engagements"] == 50
    assert len(data["top"]) == 4


def test_summary_empty(session):
    data = tweet_stats_service.summary(session, now=NOW)
    assert data["published"] == 0 and data["by_source"] == [] and data["totals"]["engagement_rate"] is None


def test_api_endpoints(client, mocker):
    from app import db

    with Session(db.engine) as s:
        s.add(Tweet(content="hola", status="published", source="stats", tweet_id="99",
                    published_at=datetime.now(timezone.utc)))
        s.commit()
    mocker.patch.object(x_service, "fetch_metrics", return_value={"99": {"likes": 7, "impressions": 70}})

    assert client.post("/api/stats/refresh").json()["updated"] == 1
    body = client.get("/api/stats/summary?days=7").json()
    assert body["totals"]["likes"] == 7 and body["by_source"][0]["label"] == "Stats"
    assert client.get("/api/stats/summary?days=0").status_code == 422


def test_api_refresh_errors(client, mocker, monkeypatch):
    from app import db

    with Session(db.engine) as s:
        s.add(Tweet(content="hola", status="published", tweet_id="1", published_at=datetime.now(timezone.utc)))
        s.commit()
    mocker.patch.object(x_service, "fetch_metrics", side_effect=x_service.XPublishError("X no deja"))
    r = client.post("/api/stats/refresh")
    assert r.status_code == 502 and r.json()["detail"] == "X no deja"
    mocker.patch.object(x_service, "fetch_metrics", side_effect=x_service.XNotConfiguredError("Faltan"))
    assert client.post("/api/stats/refresh").status_code == 400


def test_init_db_adds_metric_columns_to_old_table(tmp_path, monkeypatch):
    from app import db

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE tweet (id INTEGER PRIMARY KEY, content TEXT, status TEXT, source TEXT, "
                          "char_count INTEGER, created_at TIMESTAMP, published_at TIMESTAMP, tweet_id TEXT, "
                          "error_message TEXT)"))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "DATABASE_URL", "sqlite://")
    db.init_db()
    columns = {c["name"] for c in inspect(engine).get_columns("tweet")}
    assert {"impressions", "likes", "bookmarks", "metrics_updated_at", "reply_to"} <= columns

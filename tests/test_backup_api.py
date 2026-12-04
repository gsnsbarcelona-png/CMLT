def test_backup_roundtrip_and_no_duplicates(client):
    client.post("/api/tweets", json={"content": "uno", "source": "h2h"})
    client.post("/api/tweets", json={"content": "dos"})

    backup = client.get("/api/backup").json()
    assert backup["version"] == 1
    assert [t["content"] for t in backup["tweets"]] == ["uno", "dos"]

    # Restaurar sobre los mismos datos no duplica nada.
    assert client.post("/api/restore", json=backup).json() == {"tweets_added": 0}

    # Borramos todo y restauramos.
    for t in client.get("/api/tweets").json():
        client.delete(f"/api/tweets/{t['id']}")
    assert client.get("/api/tweets").json() == []
    assert client.post("/api/restore", json=backup).json() == {"tweets_added": 2}
    assert len(client.get("/api/tweets").json()) == 2


def test_restore_drops_invalid_image_urls(client):
    backup = {"tweets": [{"content": "con imagen mala", "image_url": "../.env"}]}
    assert client.post("/api/restore", json=backup).json()["tweets_added"] == 1
    assert client.get("/api/tweets").json()[0]["image_url"] is None


def test_restore_accepts_old_backup_with_templates_key(client):
    old = {"version": 1, "tweets": [{"content": "viejo"}], "templates": [{"name": "x", "template_text": "y"}]}
    assert client.post("/api/restore", json=old).json() == {"tweets_added": 1}


def test_database_url_normalization():
    from app.db import _normalize_database_url

    assert _normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert (
        _normalize_database_url("postgresql://u:p@h/db?sslmode=require")
        == "postgresql+psycopg://u:p@h/db?sslmode=require"
    )
    assert _normalize_database_url("sqlite:///./data/tweets.db") == "sqlite:///./data/tweets.db"


def test_health_checks_database(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_restore_rejects_malicious_tweet_id(client):
    payload = {"tweets": [{"content": "x", "status": "published", "tweet_id": '1" onmouseover="alert(1)'}]}
    assert client.post("/api/restore", json=payload).status_code == 422


def test_restore_rejects_unknown_status_and_recomputes_char_count(client):
    assert client.post("/api/restore", json={"tweets": [{"content": "x", "status": "hackeado"}]}).status_code == 422
    res = client.post("/api/restore", json={"tweets": [{"content": "hola 🔥", "char_count": 9999, "status": "publishing"}]})
    assert res.status_code == 200
    tweet = client.get("/api/tweets").json()
    tweet = tweet[0] if isinstance(tweet, list) else tweet["items"][0]
    assert tweet["char_count"] == 7
    assert tweet["status"] == "failed"

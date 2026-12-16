import pytest

from app.services.x_service import XPublishError


def test_create_and_get_draft(client):
    res = client.post("/api/tweets", json={"content": "hola mundo", "source": "manual"})
    assert res.status_code == 201
    tweet = res.json()
    assert tweet["status"] == "draft"
    assert tweet["char_count"] == len("hola mundo")

    res = client.get(f"/api/tweets/{tweet['id']}")
    assert res.status_code == 200
    assert res.json()["content"] == "hola mundo"


def test_list_filters_by_status(client):
    client.post("/api/tweets", json={"content": "borrador uno", "source": "manual"})
    client.post("/api/tweets", json={"content": "borrador dos", "source": "manual"})

    res = client.get("/api/tweets?status=draft")
    assert res.status_code == 200
    assert len(res.json()) == 2


def test_update_draft(client):
    tweet = client.post("/api/tweets", json={"content": "texto original", "source": "manual"}).json()

    res = client.put(f"/api/tweets/{tweet['id']}", json={"content": "texto editado"})
    assert res.status_code == 200
    assert res.json()["content"] == "texto editado"


def test_delete_draft(client):
    tweet = client.post("/api/tweets", json={"content": "para borrar", "source": "manual"}).json()

    res = client.delete(f"/api/tweets/{tweet['id']}")
    assert res.status_code == 204
    assert client.get(f"/api/tweets/{tweet['id']}").status_code == 404


def test_publish_success(client, mocker):
    mocker.patch("app.routers.tweets.publish_tweet", return_value="98765")
    tweet = client.post("/api/tweets", json={"content": "listo para publicar", "source": "manual"}).json()

    res = client.post(f"/api/tweets/{tweet['id']}/publish")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "published"
    assert body["tweet_id"] == "98765"
    assert body["published_at"] is not None


def test_publish_failure_sets_failed_status(client, mocker):
    mocker.patch("app.routers.tweets.publish_tweet", side_effect=XPublishError("credenciales inválidas"))
    tweet = client.post("/api/tweets", json={"content": "va a fallar", "source": "manual"}).json()

    res = client.post(f"/api/tweets/{tweet['id']}/publish")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "failed"
    assert body["error_message"] == "credenciales inválidas"


def test_publish_over_char_limit_rejected(client, mocker):
    publish_mock = mocker.patch("app.routers.tweets.publish_tweet")
    tweet = client.post("/api/tweets", json={"content": "a" * 281, "source": "manual"}).json()

    res = client.post(f"/api/tweets/{tweet['id']}/publish")
    assert res.status_code == 400
    publish_mock.assert_not_called()


def test_retry_after_failure(client, mocker):
    mocker.patch("app.routers.tweets.publish_tweet", side_effect=XPublishError("fallo"))
    tweet = client.post("/api/tweets", json={"content": "va a fallar", "source": "manual"}).json()
    client.post(f"/api/tweets/{tweet['id']}/publish")

    res = client.post(f"/api/tweets/{tweet['id']}/retry")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "draft"
    assert body["error_message"] is None


def test_cannot_publish_twice(client, mocker):
    mocker.patch("app.routers.tweets.publish_tweet", return_value="111")
    tweet = client.post("/api/tweets", json={"content": "único", "source": "manual"}).json()
    client.post(f"/api/tweets/{tweet['id']}/publish")

    res = client.post(f"/api/tweets/{tweet['id']}/publish")
    assert res.status_code == 409


def test_create_draft_with_image_url(client):
    res = client.post(
        "/api/tweets", json={"content": "con imagen", "source": "manual", "image_url": "/data/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.png"}
    )
    assert res.status_code == 201
    assert res.json()["image_url"] == "/data/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.png"


def test_update_draft_image_url(client):
    tweet = client.post("/api/tweets", json={"content": "sin imagen", "source": "manual"}).json()
    assert tweet["image_url"] is None

    res = client.put(
        f"/api/tweets/{tweet['id']}", json={"content": "sin imagen", "image_url": "/data/images/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.png"}
    )
    assert res.status_code == 200
    assert res.json()["image_url"] == "/data/images/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.png"


def test_publish_passes_image_url_to_publish_tweet(client, mocker):
    publish_mock = mocker.patch("app.routers.tweets.publish_tweet", return_value="1")
    tweet = client.post(
        "/api/tweets", json={"content": "con imagen", "source": "manual", "image_url": "/data/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.png"}
    ).json()

    client.post(f"/api/tweets/{tweet['id']}/publish")

    publish_mock.assert_called_once_with("con imagen", "/data/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.png")


def test_publish_twice_only_calls_x_once(client, mocker):
    # Simula un doble clic: mientras la primera peticion esta hablando con X,
    # llega la segunda. Solo una tiene que llegar a X.
    tweet = client.post("/api/tweets", json={"content": "hola"}).json()
    second = {}

    def fake_publish(content, image_url):
        second["res"] = client.post(f"/api/tweets/{tweet['id']}/publish")
        return "111"

    publish_mock = mocker.patch("app.routers.tweets.publish_tweet", side_effect=fake_publish)

    first = client.post(f"/api/tweets/{tweet['id']}/publish")

    assert publish_mock.call_count == 1
    assert second["res"].status_code == 409
    assert first.json()["status"] == "published"
    assert first.json()["tweet_id"] == "111"


def test_publish_unexpected_error_marks_failed(client, mocker):
    mocker.patch("app.routers.tweets.publish_tweet", side_effect=RuntimeError("boom"))
    tweet = client.post("/api/tweets", json={"content": "hola"}).json()

    with pytest.raises(RuntimeError):
        client.post(f"/api/tweets/{tweet['id']}/publish")

    stored = client.get("/api/tweets").json()
    assert [t["status"] for t in stored if t["id"] == tweet["id"]] == ["failed"]


def test_publish_thread_chains_each_part_as_reply(client, mocker):
    ids = iter(["100", "101", "102"])
    publish_mock = mocker.patch("app.routers.tweets.publish_tweet", side_effect=lambda *a, **k: next(ids))

    res = client.post("/api/tweets/thread", json={"parts": ["uno", "dos", "tres"], "source": "results"})

    assert res.status_code == 201
    body = res.json()
    assert body["published"] == 3 and body["error"] is None
    assert [t["tweet_id"] for t in body["tweets"]] == ["100", "101", "102"]
    calls = publish_mock.call_args_list
    assert "in_reply_to" not in calls[0].kwargs
    assert calls[1].kwargs["in_reply_to"] == "100"
    assert calls[2].kwargs["in_reply_to"] == "101"
    assert body["tweets"][1]["reply_to"] == body["tweets"][0]["id"]


def test_publish_thread_stops_at_failure_and_resumes_in_order(client, mocker):
    from app.services.x_service import XPublishError

    outcomes = iter(["100", XPublishError("límite"), "102", "103"])

    def fake(*args, **kwargs):
        value = next(outcomes)
        if isinstance(value, Exception):
            raise value
        return value

    publish_mock = mocker.patch("app.routers.tweets.publish_tweet", side_effect=fake)
    body = client.post("/api/tweets/thread", json={"parts": ["uno", "dos", "tres"]}).json()

    assert body["published"] == 1 and "parte 2" in body["error"]
    statuses = [t["status"] for t in body["tweets"]]
    assert statuses == ["published", "failed", "draft"]
    third_id = body["tweets"][2]["id"]
    # La tercera no se puede publicar hasta que salga la segunda.
    assert client.post(f"/api/tweets/{third_id}/publish").status_code == 409

    second = client.post(f"/api/tweets/{body['tweets'][1]['id']}/publish").json()
    assert second["status"] == "published"
    third = client.post(f"/api/tweets/{third_id}/publish").json()
    assert third["status"] == "published"
    assert publish_mock.call_args_list[-1].kwargs["in_reply_to"] == "102"


def test_publish_thread_validates_parts(client):
    assert client.post("/api/tweets/thread", json={"parts": ["solo una"]}).status_code == 422
    assert client.post("/api/tweets/thread", json={"parts": ["ok", "x" * 281]}).status_code == 400
    assert client.post("/api/tweets/thread", json={"parts": ["ok", "  "]}).status_code == 400


def test_x_service_passes_reply_id(mocker, monkeypatch):
    from types import SimpleNamespace

    from app.config import settings
    from app.services import x_service

    for key in ("x_api_key", "x_api_secret", "x_access_token", "x_access_token_secret"):
        monkeypatch.setattr(settings, key, "k")
    create = mocker.patch("tweepy.Client.create_tweet", return_value=SimpleNamespace(data={"id": "9"}))
    assert x_service.publish_tweet("hola", in_reply_to="5") == "9"
    assert create.call_args.kwargs["in_reply_to_tweet_id"] == "5"

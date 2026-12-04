import io

from app.routers import images as images_module
from app.services import image_store


def test_upload_image_success(client, tmp_path, monkeypatch):

    res = client.post(
        "/api/images", files={"file": ("logo.png", io.BytesIO(b"fake-png-bytes"), "image/png")}
    )

    assert res.status_code == 200
    body = res.json()
    assert body["image_url"].startswith("/data/images/")
    assert body["image_url"].endswith(".png")
    assert image_store.count() == 1
    assert image_store.load(body["image_url"].rsplit("/", 1)[1]) == (b"fake-png-bytes", "image/png")


def test_upload_image_rejects_unsupported_content_type(client, tmp_path, monkeypatch):

    res = client.post(
        "/api/images", files={"file": ("doc.pdf", io.BytesIO(b"%PDF-1.4"), "application/pdf")}
    )

    assert res.status_code == 400
    assert image_store.count() == 0


def test_upload_image_rejects_empty_file(client, tmp_path, monkeypatch):
    res = client.post("/api/images", files={"file": ("logo.png", io.BytesIO(b""), "image/png")})

    assert res.status_code == 400


def test_upload_image_rejects_over_size_limit(client, tmp_path, monkeypatch):
    too_big = b"x" * (images_module.MAX_IMAGE_BYTES + 1)

    res = client.post("/api/images", files={"file": ("logo.png", io.BytesIO(too_big), "image/png")})

    assert res.status_code == 400
    assert "5 MB" in res.json()["detail"]
    assert image_store.count() == 0


def test_upload_image_accepts_jpeg_and_webp(client, tmp_path, monkeypatch):
    for content_type, ext in (("image/jpeg", ".jpg"), ("image/webp", ".webp")):
        res = client.post("/api/images", files={"file": ("x", io.BytesIO(b"bytes"), content_type)})
        assert res.status_code == 200
        assert res.json()["image_url"].endswith(ext)


def test_uploaded_image_is_served_from_database(client):
    url = client.post("/api/images", files={"file": ("logo.png", io.BytesIO(b"fake-png-bytes"), "image/png")}).json()[
        "image_url"
    ]
    res = client.get(url)
    assert res.status_code == 200
    assert res.content == b"fake-png-bytes"
    assert res.headers["content-type"] == "image/png"
    assert client.get("/data/images/" + "f" * 32 + ".png").status_code == 404
    assert client.get("/data/images/..%2F.env").status_code == 404


def test_legacy_disk_image_still_served(client, tmp_path, monkeypatch):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / ("a" * 32 + ".png")).write_bytes(b"old")
    monkeypatch.setattr(image_store, "LEGACY_DIR", legacy)
    assert client.get("/data/images/" + "a" * 32 + ".png").content == b"old"


def test_prune_orphans_keeps_images_in_use(client):
    from datetime import datetime, timedelta, timezone

    used = client.post("/api/images", files={"file": ("a.png", io.BytesIO(b"a"), "image/png")}).json()["image_url"]
    client.post("/api/images", files={"file": ("b.png", io.BytesIO(b"b"), "image/png")})
    client.post("/api/tweets", json={"content": "x", "image_url": used})

    assert image_store.prune_orphans() == 0  # recientes: no se tocan
    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert image_store.prune_orphans(now=later) == 1
    assert image_store.count() == 1
    assert client.get(used).status_code == 200

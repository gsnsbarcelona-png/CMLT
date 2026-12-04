"""Almacen de imagenes propias (subidas, tarjetas y composiciones).

Se guardan en la base de datos (tabla storedimage) y no en disco: en el plan
gratuito de Render el disco es efimero y se borra en cada despliegue o
reinicio, mientras que la base (Postgres via DATABASE_URL) persiste. La URL
publica no cambia ("/data/images/<32 hex>.<ext>"), asi que los tweets ya
guardados siguen funcionando. Las imagenes antiguas que aun esten en disco
(data/images) se sirven igual como respaldo."""

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func
from sqlmodel import Session, select

from app import db
from app.models import StoredImage, Tweet

logger = logging.getLogger(__name__)

LEGACY_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "images"
URL_PREFIX = "/data/images/"
CONTENT_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}
# Imagenes que ningun tweet usa y llevan este tiempo guardadas se borran al
# arrancar: son tarjetas generadas y descartadas (el plan gratuito de Neon
# tiene 0,5 GB).
ORPHAN_MAX_AGE = timedelta(days=30)


def url_for(name: str) -> str:
    return URL_PREFIX + name


def _content_type(name: str) -> str:
    return CONTENT_TYPES.get(name.rsplit(".", 1)[-1].lower(), "application/octet-stream")


def exists(name: str) -> bool:
    with Session(db.engine) as session:
        return session.get(StoredImage, name) is not None


def save(name: str, data: bytes) -> str:
    """Guarda (o reemplaza) la imagen y devuelve su URL publica."""
    with Session(db.engine) as session:
        image = session.get(StoredImage, name)
        if image is None:
            image = StoredImage(name=name, content_type=_content_type(name), data=data)
        else:
            image.data = data
        session.add(image)
        session.commit()
    return url_for(name)


def load(name: str) -> tuple[bytes, str] | None:
    """(bytes, content_type) o None si no existe."""
    with Session(db.engine) as session:
        image = session.get(StoredImage, name)
        if image is not None:
            return image.data, image.content_type
    legacy = LEGACY_DIR / name
    if "/" not in name and legacy.is_file():
        return legacy.read_bytes(), _content_type(name)
    return None


def prune_orphans(now: datetime | None = None) -> int:
    """Borra imagenes viejas que ningun tweet referencia. Devuelve cuantas."""
    cutoff = (now or datetime.now(timezone.utc)) - ORPHAN_MAX_AGE
    with Session(db.engine) as session:
        used = {
            url.removeprefix(URL_PREFIX)
            for url in session.exec(select(Tweet.image_url).where(Tweet.image_url.is_not(None))).all()
            if url.startswith(URL_PREFIX)
        }
        old = session.exec(select(StoredImage.name).where(StoredImage.created_at < cutoff)).all()
        doomed = [name for name in old if name not in used]
        if doomed:
            session.exec(delete(StoredImage).where(StoredImage.name.in_(doomed)))
            session.commit()
    return len(doomed)


def count() -> int:
    with Session(db.engine) as session:
        return session.exec(select(func.count()).select_from(StoredImage)).one()

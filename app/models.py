from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Column, LargeBinary
from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Tweet(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    content: str
    status: str = Field(default="draft")  # draft | publishing | published | failed
    source: str = Field(default="manual")  # modo de Compose que lo genero (calendar, stats, manual...)
    char_count: int = 0
    created_at: datetime = Field(default_factory=_utcnow)
    published_at: Optional[datetime] = None
    tweet_id: Optional[str] = None
    error_message: Optional[str] = None
    image_url: Optional[str] = None  # ruta propia ("/data/images/...") o URL externa (escudo de lolesports.com)
    # Hilo: id (de esta tabla) de la parte anterior. Al publicar, el tweet se
    # manda como respuesta al tweet de X de esa parte, asi quedan encadenados.
    reply_to: Optional[int] = None
    # Metricas publicas de X (GET /2/tweets public_metrics), solo en publicados.
    # None = nunca se han leido; se actualizan a mano desde la pestana Stats.
    impressions: Optional[int] = None
    likes: Optional[int] = None
    retweets: Optional[int] = None
    replies: Optional[int] = None
    quotes: Optional[int] = None
    bookmarks: Optional[int] = None
    metrics_updated_at: Optional[datetime] = None
    # Importado del CSV de X con solo la fecha (sin hora): no cuenta en el
    # analisis por hora de publicacion.
    time_unknown: Optional[bool] = None


class StoredImage(SQLModel, table=True):
    """Imagen propia guardada en la base (ver services/image_store.py)."""

    name: str = Field(primary_key=True, max_length=40)  # "<32 hex>.<ext>"
    content_type: str
    data: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    created_at: datetime = Field(default_factory=_utcnow, index=True)

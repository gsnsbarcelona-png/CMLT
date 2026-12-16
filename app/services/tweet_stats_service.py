"""Estadisticas de nuestros tweets publicados.

Las metricas (impresiones, likes, RTs, respuestas, citas y guardados) se leen
de X con tweepy (GET /2/tweets, public_metrics) y se guardan en la propia fila
del tweet. El resumen se calcula aqui, sobre la base, sin volver a llamar a X:
cada lectura de X cuenta para el limite/coste del plan, asi que solo se pide
al pulsar "Actualizar" y nunca dos veces en menos de una hora por tweet."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.models import Tweet
from app.services import x_service
from app.services.lolesports_service import MADRID_TZ

REFRESH_COOLDOWN = timedelta(hours=1)
MAX_REFRESH = 300  # tweets por actualizacion (3 peticiones a X como mucho)
TOP_N = 5
WEEKDAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
ENGAGEMENT_FIELDS = ("likes", "retweets", "replies", "quotes", "bookmarks")
# `source` es el modo de Compose que genero el tweet (ver static/index.html).
SOURCE_LABELS = {
    "manual": "Manual",
    "calendar": "Calendario",
    "match-day": "Día de partido",
    "results": "Resultados",
    "weekly-pack": "Pack semanal",
    "stats": "Stats",
    "top-ranking": "Top/Ranking",
    "duel": "Duelo 1v1",
    "h2h": "H2H Hoy",
    "lec-compare": "Cruce LEC",
    "anniversary": "Efeméride",
    "team-intro": "Conoce al equipo",
    "x-import": "Fuera de la app (CSV)",
}


def _utc(value: datetime | None) -> datetime | None:
    # SQLite devuelve las fechas sin zona; se guardan siempre en UTC.
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _published_since(session: Session, since: datetime) -> list[Tweet]:
    query = select(Tweet).where(Tweet.status == "published", Tweet.tweet_id.is_not(None))
    return [t for t in session.exec(query) if (_utc(t.published_at) or since) >= since]


def refresh_metrics(session: Session, days: int = 30, now: datetime | None = None) -> dict:
    """Pide a X las metricas de los tweets publicados en los ultimos `days`
    dias que no se hayan actualizado en la ultima hora."""
    now = now or datetime.now(timezone.utc)
    tweets = _published_since(session, now - timedelta(days=days))
    due = [t for t in tweets if t.metrics_updated_at is None or _utc(t.metrics_updated_at) <= now - REFRESH_COOLDOWN]
    due.sort(key=lambda t: _utc(t.published_at) or now, reverse=True)
    due = due[:MAX_REFRESH]
    if not due:
        return {"updated": 0, "skipped_recent": len(tweets), "missing": 0}

    metrics = x_service.fetch_metrics([t.tweet_id for t in due])
    updated = 0
    for tweet in due:
        values = metrics.get(tweet.tweet_id)
        if values is None:
            continue  # borrado en X o no accesible: se deja como estaba
        for field, value in values.items():
            setattr(tweet, field, value)
        tweet.metrics_updated_at = now
        session.add(tweet)
        updated += 1
    session.commit()
    return {"updated": updated, "skipped_recent": len(tweets) - len(due), "missing": len(due) - updated}


@dataclass
class _Bucket:
    posts: int = 0
    impressions: int = 0
    engagements: int = 0

    def add(self, tweet: Tweet) -> None:
        self.posts += 1
        self.impressions += tweet.impressions or 0
        self.engagements += _engagements(tweet)

    def as_dict(self, key: str, label: str) -> dict:
        return {
            "key": key,
            "label": label,
            "posts": self.posts,
            "avg_impressions": round(self.impressions / self.posts) if self.posts else 0,
            "avg_engagements": round(self.engagements / self.posts, 1) if self.posts else 0,
            "engagement_rate": _rate(self.engagements, self.impressions),
        }


def _engagements(tweet: Tweet) -> int:
    return sum(getattr(tweet, f) or 0 for f in ENGAGEMENT_FIELDS)


def _rate(engagements: int, impressions: int) -> float | None:
    return round(100 * engagements / impressions, 2) if impressions else None


def _grouped(tweets: list[Tweet], key_fn, label_fn, order_fn) -> list[dict]:
    buckets: dict = {}
    for tweet in tweets:
        buckets.setdefault(key_fn(tweet), _Bucket()).add(tweet)
    rows = [bucket.as_dict(str(key), label_fn(key)) for key, bucket in buckets.items()]
    return sorted(rows, key=order_fn)


def summary(session: Session, days: int = 30, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    published = _published_since(session, now - timedelta(days=days))
    measured = [t for t in published if t.metrics_updated_at is not None]
    # Para comparar formatos y horas cuenta cada publicacion una vez: un hilo
    # vale por su primera parte (las respuestas siempre tienen menos alcance).
    posts = [t for t in measured if t.reply_to is None]

    totals = {f: sum(getattr(t, f) or 0 for t in measured) for f in ("impressions", *ENGAGEMENT_FIELDS)}
    engagements = sum(totals[f] for f in ENGAGEMENT_FIELDS)

    def madrid(t: Tweet) -> datetime:
        return _utc(t.published_at).astimezone(MADRID_TZ)

    by_avg = lambda row: (-row["avg_impressions"], -row["avg_engagements"])  # noqa: E731
    top = sorted(measured, key=lambda t: (_engagements(t), t.impressions or 0), reverse=True)[:TOP_N]
    last = max((_utc(t.metrics_updated_at) for t in measured), default=None)
    return {
        "days": days,
        "published": len(published),
        "measured": len(measured),
        "last_updated": last.isoformat() if last else None,
        "totals": {**totals, "engagements": engagements, "engagement_rate": _rate(engagements, totals["impressions"])},
        "by_source": _grouped(posts, lambda t: t.source, lambda k: SOURCE_LABELS.get(k, k), by_avg),
        "by_hour": _grouped(
            [t for t in posts if t.published_at and not t.time_unknown],
            lambda t: madrid(t).hour,
            lambda h: f"{int(h):02d}:00",
            lambda row: int(row["key"]),
        ),
        "by_weekday": _grouped(
            [t for t in posts if t.published_at],
            lambda t: madrid(t).weekday(),
            lambda d: WEEKDAYS[int(d)],
            lambda row: int(row["key"]),
        ),
        "top": [
            {
                "id": t.id,
                "tweet_id": t.tweet_id,
                "source": t.source,
                "source_label": SOURCE_LABELS.get(t.source, t.source),
                "content": t.content,
                "published_at": _utc(t.published_at).isoformat() if t.published_at else None,
                "impressions": t.impressions,
                "engagements": _engagements(t),
                **{f: getattr(t, f) for f in ENGAGEMENT_FIELDS},
            }
            for t in top
        ],
    }

"""Importa el CSV de metricas que exporta X (analytics.x.com).

Es la alternativa gratis a leer las metricas por la API (que cuesta lecturas
del plan). X no publica la lista exacta de columnas y la ha cambiado varias
veces (el export antiguo "Tweet id, Tweet text, time, impressions, ...", el
nuevo "Post id, Date, Post text, Impressions, ...", y en espanol si la cuenta
esta en espanol), asi que las cabeceras se reconocen por alias, sin importar
mayusculas, tildes, espacios o guiones bajos.

- Las filas de tweets publicados desde la app actualizan sus metricas.
- El resto (publicados a mano en X) se pueden anadir como tweets con origen
  "x-import" para que cuenten en las estadisticas; no salen en el Historial.
  Las respuestas a otras cuentas (texto que empieza por @) se omiten: no son
  publicaciones propias y bajarian las medias."""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.models import Tweet
from app.services import char_count

IMPORT_SOURCE = "x-import"
MAX_ROWS = 10_000

# Campo propio -> cabeceras posibles (ya normalizadas: minusculas, sin
# tildes, un espacio entre palabras).
ALIASES: dict[str, tuple[str, ...]] = {
    "tweet_id": ("tweet id", "post id", "id", "id del tweet", "id del post", "id de la publicacion",
                 "identificador del post", "identificador del tweet"),
    "permalink": ("tweet permalink", "post permalink", "post link", "permalink", "link", "url",
                  "enlace", "enlace del post", "enlace del tweet", "enlace permanente"),
    "text": ("tweet text", "post text", "text", "texto", "texto del tweet", "texto del post",
             "texto de la publicacion"),
    "time": ("time", "date", "created at", "fecha", "hora", "fecha de creacion"),
    "impressions": ("impressions", "impresiones", "visualizaciones", "views"),
    "likes": ("likes", "like", "me gusta", "favorites"),
    "retweets": ("retweets", "reposts", "repost", "retuits", "republicaciones", "reposts del post"),
    "replies": ("replies", "respuestas"),
    "quotes": ("quotes", "quote posts", "citas", "posts citados"),
    "bookmarks": ("bookmarks", "guardados", "elementos guardados", "marcadores"),
}
METRICS = ("impressions", "likes", "retweets", "replies", "quotes", "bookmarks")
STATUS_ID_RE = re.compile(r"/status(?:es)?/(\d{1,25})")
DIGITS_RE = re.compile(r"^\d{1,25}$")
DATE_FORMATS = (
    ("%Y-%m-%d %H:%M %z", True),
    ("%Y-%m-%d %H:%M:%S %z", True),
    ("%Y-%m-%d %H:%M:%S", True),
    ("%Y-%m-%d %H:%M", True),
    ("%a, %b %d, %Y", False),  # "Mon, Dec 15, 2025" (export nuevo: solo dia)
    ("%b %d, %Y", False),
    ("%Y-%m-%d", False),
    ("%d/%m/%Y %H:%M", True),
    ("%d/%m/%Y", False),
)


class CsvImportError(ValueError):
    pass


@dataclass
class ImportResult:
    rows: int = 0
    updated: int = 0  # tweets de la app con metricas actualizadas
    added: int = 0  # tweets de fuera de la app anadidos
    external_updated: int = 0  # tweets de fuera ya importados antes
    skipped_external: int = 0  # de fuera, sin importar (opcion desactivada)
    skipped_replies: int = 0
    skipped_invalid: int = 0
    columns: list[str] = field(default_factory=list)


def _normalize(header: str) -> str:
    text = unicodedata.normalize("NFKD", header).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[_\-]+", " ", text).lower().split())


def _map_columns(headers: list[str]) -> dict[str, int]:
    lookup = {alias: name for name, aliases in ALIASES.items() for alias in aliases}
    mapping: dict[str, int] = {}
    for index, header in enumerate(headers):
        name = lookup.get(_normalize(header))
        if name and name not in mapping:
            mapping[name] = index
    return mapping


def _to_int(value: str) -> int | None:
    value = (value or "").strip().replace("\u00a0", "").replace(" ", "")
    if not value or value == "-":
        return None
    if re.fullmatch(r"\d+[.,]0+", value):  # el export antiguo pone "123.0"
        value = re.split(r"[.,]", value)[0]
    value = value.replace(".", "").replace(",", "")  # separador de miles
    return int(value) if value.isdigit() else None


def parse_time(value: str) -> tuple[datetime | None, bool]:
    """Devuelve (fecha en UTC, si trae hora). Sin zona se asume UTC, que es
    como exporta X."""
    value = (value or "").strip()
    if not value:
        return None, False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        has_time = "T" in value or ":" in value
    except ValueError:
        parsed, has_time = None, False
        for fmt, with_time in DATE_FORMATS:
            try:
                parsed, has_time = datetime.strptime(value, fmt), with_time
                break
            except ValueError:
                continue
    if parsed is None:
        return None, False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc), has_time


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _rows(data: bytes) -> tuple[list[str], list[list[str]]]:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        headers = next(reader)
    except StopIteration as exc:
        raise CsvImportError("El archivo está vacío.") from exc
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(rows) > MAX_ROWS:
        raise CsvImportError(f"El CSV tiene más de {MAX_ROWS} filas: exporta un periodo más corto.")
    return headers, rows


def import_csv(session: Session, data: bytes, include_external: bool = True,
               now: datetime | None = None) -> ImportResult:
    now = now or datetime.now(timezone.utc)
    headers, rows = _rows(data)
    columns = _map_columns(headers)
    metric_columns = [m for m in METRICS if m in columns]
    if ("tweet_id" not in columns and "permalink" not in columns) or not metric_columns:
        found = ", ".join(h.strip() for h in headers[:12] if h.strip()) or "ninguna"
        raise CsvImportError(
            "No parece el CSV de analytics de X: hace falta una columna con el id o el enlace del "
            f"post y alguna métrica (impresiones, likes...). Columnas encontradas: {found}."
        )

    result = ImportResult(rows=len(rows), columns=sorted(columns))
    existing = {
        t.tweet_id: t for t in session.exec(select(Tweet).where(Tweet.tweet_id.is_not(None)))
    }

    def cell(row: list[str], name: str) -> str:
        index = columns.get(name)
        return row[index].strip() if index is not None and index < len(row) else ""

    for row in rows:
        tweet_id = cell(row, "tweet_id")
        if not DIGITS_RE.match(tweet_id):
            match = STATUS_ID_RE.search(cell(row, "permalink"))
            tweet_id = match.group(1) if match else ""
        if not tweet_id:
            result.skipped_invalid += 1
            continue
        metrics = {m: _to_int(cell(row, m)) for m in metric_columns}
        metrics = {m: v for m, v in metrics.items() if v is not None}
        if not metrics:
            result.skipped_invalid += 1
            continue

        tweet = existing.get(tweet_id)
        if tweet is None:
            text = cell(row, "text")
            if text.startswith("@"):
                result.skipped_replies += 1
                continue
            if not include_external:
                result.skipped_external += 1
                continue
            published_at, has_time = parse_time(cell(row, "time"))
            if not text or published_at is None:
                result.skipped_invalid += 1
                continue
            tweet = Tweet(
                content=text,
                status="published",
                source=IMPORT_SOURCE,
                char_count=char_count.count_chars(text),
                created_at=published_at,
                published_at=published_at,
                tweet_id=tweet_id,
                time_unknown=not has_time or None,
            )
            existing[tweet_id] = tweet
            result.added += 1
        elif tweet.source == IMPORT_SOURCE:
            result.external_updated += 1
        else:
            result.updated += 1

        for name, value in metrics.items():
            setattr(tweet, name, value)
        tweet.metrics_updated_at = now
        session.add(tweet)

    session.commit()
    return result

from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
import tweepy

from app.config import settings
from app.services.image_urls import is_allowed_image_url


class XPublishError(Exception):
    pass


class XNotConfiguredError(XPublishError):
    pass


def get_x_client() -> tweepy.Client:
    return tweepy.Client(
        consumer_key=settings.x_api_key,
        consumer_secret=settings.x_api_secret,
        access_token=settings.x_access_token,
        access_token_secret=settings.x_access_token_secret,
    )


def get_x_api_v1() -> tweepy.API:
    """La subida de medios sigue siendo solo v1.1 en la API de X (v2 no tiene
    endpoint propio de upload) -- mismas 4 credenciales, distinto cliente."""
    auth = tweepy.OAuth1UserHandler(
        settings.x_api_key, settings.x_api_secret, settings.x_access_token, settings.x_access_token_secret
    )
    return tweepy.API(auth)


def _load_image_bytes(image_url: str) -> tuple[bytes, str]:
    """Devuelve (bytes, filename) para subir a X. Una image_url propia
    ("/data/images/x.png", armada por POST /api/images) se lee del almacen
    de imagenes (base de datos); una externa (ej. escudo de static.lolesports.com) se descarga."""
    if not is_allowed_image_url(image_url):
        raise XPublishError("La imagen adjunta no es válida.")

    if urlparse(image_url).scheme in ("http", "https"):
        try:
            response = httpx.get(image_url, timeout=10.0, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise XPublishError("No se pudo descargar la imagen para adjuntarla al tweet.") from exc
        return response.content, Path(urlparse(image_url).path).name or "image.png"

    from app.services import image_store

    name = image_url.removeprefix(image_store.URL_PREFIX)
    stored = image_store.load(name)
    if stored is None:
        raise XPublishError("No se encontró la imagen adjunta en el servidor.")
    return stored[0], name


def publish_tweet(text: str, image_url: str | None = None, in_reply_to: str | None = None) -> str:
    """Publica un tweet (opcionalmente con una imagen adjunta) y devuelve el
    id devuelto por X. Con `in_reply_to` (id de X) se publica como respuesta
    a ese tweet: asi se encadenan las partes de un hilo.

    Levanta XPublishError con un mensaje en espanol listo para mostrar al
    usuario si algo falla; nunca deja pasar la excepcion cruda de tweepy.
    """
    if not settings.x_configured:
        raise XNotConfiguredError(
            "Faltan configurar las credenciales de X (X_API_KEY, X_API_SECRET, "
            "X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET) en tu archivo .env."
        )

    media_ids: list[str] = []
    if image_url:
        contents, filename = _load_image_bytes(image_url)
        try:
            media = get_x_api_v1().media_upload(filename=filename, file=BytesIO(contents))
        except tweepy.errors.TweepyException as exc:
            raise XPublishError("X rechazó la imagen adjunta. Prueba con otra o sin imagen.") from exc
        media_ids.append(str(media.media_id))

    client = get_x_client()
    try:
        response = client.create_tweet(text=text, media_ids=media_ids or None, in_reply_to_tweet_id=in_reply_to)
    except tweepy.errors.Unauthorized as exc:
        raise XPublishError(
            "Las credenciales de X son inválidas o expiraron. Revisa las keys en tu archivo .env."
        ) from exc
    except tweepy.errors.Forbidden as exc:
        body = str(exc).lower()
        if "duplicate" in body:
            raise XPublishError(
                "X rechazó el tweet por ser muy similar a uno reciente. Modifica el texto e intenta de nuevo."
            ) from exc
        raise XPublishError(
            "X rechazó la publicación (permisos insuficientes). Verifica que tu app tenga permisos "
            "'Read and Write' y que hayas regenerado el Access Token después de cambiarlos."
        ) from exc
    except tweepy.errors.TooManyRequests as exc:
        raise XPublishError(
            "Límite de publicaciones alcanzado (plan Free: ~500 posts/mes). Reintenta más tarde."
        ) from exc
    except tweepy.errors.BadRequest as exc:
        raise XPublishError(f"X rechazó la solicitud: {exc}") from exc
    except tweepy.errors.TwitterServerError as exc:
        raise XPublishError("Error del lado de X, prueba de nuevo en unos minutos.") from exc
    except tweepy.TweepyException as exc:
        raise XPublishError("No se pudo conectar con X. Revisa tu conexión a internet.") from exc

    return str(response.data["id"])


METRIC_FIELDS = {
    "impression_count": "impressions",
    "like_count": "likes",
    "retweet_count": "retweets",
    "reply_count": "replies",
    "quote_count": "quotes",
    "bookmark_count": "bookmarks",
}
MAX_IDS_PER_REQUEST = 100  # limite de GET /2/tweets


def fetch_metrics(tweet_ids: list[str]) -> dict[str, dict[str, int]]:
    """Lee las metricas publicas de nuestros tweets (likes, RTs, respuestas,
    citas, guardados e impresiones) en lotes de 100 ids por peticion.

    Devuelve {id_de_x: {"likes": .., "impressions": .., ...}}. Un tweet que ya
    no existe (borrado en X) simplemente no aparece. Levanta XPublishError con
    un mensaje en espanol si X rechaza la lectura."""
    if not settings.x_configured:
        raise XNotConfiguredError(
            "Faltan configurar las credenciales de X (X_API_KEY, X_API_SECRET, "
            "X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET)."
        )
    client = get_x_client()
    result: dict[str, dict[str, int]] = {}
    for start in range(0, len(tweet_ids), MAX_IDS_PER_REQUEST):
        batch = tweet_ids[start : start + MAX_IDS_PER_REQUEST]
        try:
            response = client.get_tweets(ids=batch, tweet_fields=["public_metrics"], user_auth=True)
        except tweepy.errors.Unauthorized as exc:
            raise XPublishError("Las credenciales de X son inválidas o expiraron.") from exc
        except tweepy.errors.Forbidden as exc:
            raise XPublishError(
                "X no deja leer las métricas con este plan o esta app (sin acceso de lectura o sin créditos)."
            ) from exc
        except tweepy.errors.TooManyRequests as exc:
            raise XPublishError("Límite de lecturas de X alcanzado. Prueba más tarde.") from exc
        except tweepy.errors.TwitterServerError as exc:
            raise XPublishError("Error del lado de X, prueba de nuevo en unos minutos.") from exc
        except tweepy.TweepyException as exc:
            raise XPublishError("No se pudo conectar con X para leer las métricas.") from exc
        for tweet in response.data or []:
            metrics = tweet.data.get("public_metrics") or {}
            result[str(tweet["id"])] = {
                ours: int(metrics[theirs]) for theirs, ours in METRIC_FIELDS.items() if theirs in metrics
            }
    return result

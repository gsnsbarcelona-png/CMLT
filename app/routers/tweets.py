from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select, update

from app.db import get_session
from app.models import Tweet
from app.services import char_count
from app.services.image_urls import validate_image_url
from app.services.x_service import XPublishError, publish_tweet

router = APIRouter(prefix="/api/tweets", tags=["tweets"])


class TweetCreate(BaseModel):
    content: str
    source: str = Field(default="manual", pattern=r"^[a-z0-9_-]{1,32}$")
    image_url: str | None = None

    _check_image_url = field_validator("image_url")(validate_image_url)


class TweetUpdate(BaseModel):
    content: str
    image_url: str | None = None

    _check_image_url = field_validator("image_url")(validate_image_url)


@router.post("", status_code=201)
def create_tweet(payload: TweetCreate, session: Session = Depends(get_session)) -> Tweet:
    tweet = Tweet(
        content=payload.content,
        source=payload.source,
        char_count=char_count.count_chars(payload.content),
        image_url=payload.image_url,
    )
    session.add(tweet)
    session.commit()
    session.refresh(tweet)
    return tweet


@router.get("")
def list_tweets(status: str | None = None, session: Session = Depends(get_session)) -> list[Tweet]:
    query = select(Tweet)
    if status:
        query = query.where(Tweet.status == status)
    query = query.order_by(Tweet.created_at.desc())
    return list(session.exec(query))


@router.get("/{tweet_id}")
def get_tweet(tweet_id: int, session: Session = Depends(get_session)) -> Tweet:
    tweet = session.get(Tweet, tweet_id)
    if tweet is None:
        raise HTTPException(status_code=404, detail="Tweet no encontrado.")
    return tweet


@router.put("/{tweet_id}")
def update_tweet(tweet_id: int, payload: TweetUpdate, session: Session = Depends(get_session)) -> Tweet:
    tweet = session.get(Tweet, tweet_id)
    if tweet is None:
        raise HTTPException(status_code=404, detail="Tweet no encontrado.")
    if tweet.status != "draft":
        raise HTTPException(status_code=409, detail="Solo se pueden editar borradores.")
    tweet.content = payload.content
    tweet.char_count = char_count.count_chars(payload.content)
    tweet.image_url = payload.image_url
    session.add(tweet)
    session.commit()
    session.refresh(tweet)
    return tweet


@router.delete("/{tweet_id}", status_code=204)
def delete_tweet(tweet_id: int, session: Session = Depends(get_session)) -> None:
    tweet = session.get(Tweet, tweet_id)
    if tweet is None:
        raise HTTPException(status_code=404, detail="Tweet no encontrado.")
    if tweet.status == "published":
        raise HTTPException(status_code=409, detail="No se puede borrar un tweet ya publicado.")
    session.delete(tweet)
    session.commit()


@router.post("/{tweet_id}/publish")
def publish(tweet_id: int, session: Session = Depends(get_session)) -> Tweet:
    tweet = session.get(Tweet, tweet_id)
    if tweet is None:
        raise HTTPException(status_code=404, detail="Tweet no encontrado.")
    if tweet.status == "published":
        raise HTTPException(status_code=409, detail="Este tweet ya fue publicado.")

    current_count = char_count.count_chars(tweet.content)
    if current_count > char_count.TWEET_CHAR_LIMIT:
        raise HTTPException(
            status_code=400,
            detail=f"El tweet supera el límite de {char_count.TWEET_CHAR_LIMIT} caracteres ({current_count}).",
        )

    # Se "toma" el tweet de forma atomica antes de llamar a X: con un doble
    # clic o dos pestanas, solo una peticion pasa de draft/failed a
    # "publishing"; la otra recibe 409 y nunca llega a X.
    claimed = session.exec(
        update(Tweet)
        .where(Tweet.id == tweet_id, Tweet.status.in_(("draft", "failed")))
        .values(status="publishing")
    )
    session.commit()
    if claimed.rowcount != 1:
        raise HTTPException(status_code=409, detail="Este tweet ya se está publicando o ya fue publicado.")
    session.refresh(tweet)

    try:
        remote_id = publish_tweet(tweet.content, tweet.image_url)
    except Exception as exc:
        tweet.status = "failed"
        tweet.error_message = str(exc) if isinstance(exc, XPublishError) else "Error inesperado al publicar."
        session.add(tweet)
        session.commit()
        session.refresh(tweet)
        if not isinstance(exc, XPublishError):
            raise
        return tweet

    tweet.status = "published"
    tweet.tweet_id = remote_id
    tweet.published_at = datetime.now(timezone.utc)
    tweet.error_message = None
    session.add(tweet)
    session.commit()
    session.refresh(tweet)
    return tweet


@router.post("/{tweet_id}/retry")
def retry(tweet_id: int, session: Session = Depends(get_session)) -> Tweet:
    tweet = session.get(Tweet, tweet_id)
    if tweet is None:
        raise HTTPException(status_code=404, detail="Tweet no encontrado.")
    # "publishing" solo queda colgado si el server se cayo a mitad de una
    # publicacion; se permite reintentarlo a mano.
    if tweet.status not in ("failed", "publishing"):
        raise HTTPException(status_code=409, detail="Solo se pueden reintentar tweets fallidos.")
    tweet.status = "draft"
    tweet.error_message = None
    session.add(tweet)
    session.commit()
    session.refresh(tweet)
    return tweet

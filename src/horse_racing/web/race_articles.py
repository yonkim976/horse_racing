"""Read published analysis posts through the existing web database session."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from horse_racing.db.models import ARTICLE_SLUG_PATTERN, RaceArticle

_SLUG = re.compile(ARTICLE_SLUG_PATTERN)


def is_article_slug(slug: str) -> bool:
    return len(slug) <= 120 and _SLUG.fullmatch(slug) is not None


def load_article_summaries(session: Session) -> list[dict]:
    fields = ("date", "date_label", "race", "start_time", "title", "description")
    statement = select(
        RaceArticle.slug, *(RaceArticle.content[key].as_string().label(key) for key in fields),
    ).order_by(
        RaceArticle.race_date.desc(), RaceArticle.start_time.asc().nulls_last(), RaceArticle.slug,
    )
    return [dict(row) for row in session.execute(statement).mappings()]


def load_article(session: Session, slug: str) -> dict | None:
    article = session.scalar(select(RaceArticle.content).where(RaceArticle.slug == slug))
    if article and article.get("runners"):
        # JSONB does not preserve object insertion order.
        runners = sorted(article["runners"].items(), key=lambda entry: int(entry[0]))
        return {**article, "runners": dict(runners)}
    return article


def load_article_paths(session: Session) -> list[str]:
    return [
        f"/articles/{slug}"
        for slug in session.scalars(select(RaceArticle.slug).order_by(RaceArticle.slug))
    ]

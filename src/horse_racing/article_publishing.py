"""Validate article documents and publish them through the operator's DB connection."""

import json
import re
import sys
from datetime import date, time
from pathlib import Path
from typing import Annotated, Literal, NotRequired, TypedDict, get_args
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from horse_racing.db.models import ARTICLE_SLUG_PATTERN, RaceArticle

MAX_ARTICLE_BYTES = 256 * 1024
_THIRD_PARTY_DATA = re.compile(
    r"검\s*빛|gumvit|인기도|(?<![가-힣])인기|전문지|전문위원|[0-9]+\s*점\b",
    re.I,
)
NonemptyText = Annotated[str, Field(min_length=1)]
RunnerNumber = Annotated[str, Field(pattern=r"^[1-9][0-9]?$")]
Probability = Annotated[str, Field(pattern=r"^(?:\d{1,2}(?:\.\d+)?|100(?:\.0+)?)%$")]
Reason = Annotated[str, Field(pattern=r"\S")]
AuthoringRaceType = Literal[
    "우승 1순위 뚜렷 · 2·3착 혼전", "우승 후보 2두 · 3착권 혼전", "우승권 혼전", "입상권 전체 혼전",
]
RaceType = Literal[
    AuthoringRaceType, "강축 1두 · 후착 혼전", "복승 중심 2두 · 3착권 혼전",
]
RACE_TYPES = get_args(AuthoringRaceType)
TWO_CONTENDER_RACE_TYPES = ("우승 후보 2두 · 3착권 혼전", "복승 중심 2두 · 3착권 혼전")


def _https_source(value: str) -> str:
    if any(character.isspace() or ord(character) < 32 or character == "\\" for character in value):
        raise ValueError("출처는 올바른 HTTPS 주소여야 합니다.")
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username is not None:
        raise ValueError("출처는 올바른 HTTPS 주소여야 합니다.")
    return value


class SourceLink(TypedDict):
    label: Reason
    url: Annotated[str, Field(max_length=2048), AfterValidator(_https_source)]


SourceLinks = Annotated[list[SourceLink], Field(max_length=6)]


class Bullet(TypedDict):
    lead: NotRequired[str]
    text: NonemptyText


class Phase(TypedDict):
    phase: NonemptyText
    text: NonemptyText
    sources: NotRequired[SourceLinks]


class SelectionReason(TypedDict):
    number: RunnerNumber
    text: Reason
    sources: NotRequired[SourceLinks]


class FinalSelection(SelectionReason):
    role: Literal["우승 도전", "입상 도전"]
    center: NotRequired[Literal["우승 1순위", "주요 우승 후보", "축", "복승 중심"]]


class Recommendation(TypedDict):
    race_type: RaceType
    final: Annotated[list[FinalSelection], Field(min_length=5, max_length=5)]
    extras: NotRequired[Annotated[list[SelectionReason], Field(max_length=2)]]
    sources: NotRequired[SourceLinks]


class Pick(TypedDict):
    number: RunnerNumber
    text: str


class PickGroup(TypedDict):
    label: NonemptyText
    horses: Annotated[list[Pick], Field(min_length=1)]


class Runner(TypedDict):
    name: NonemptyText
    record_label: NonemptyText
    record: NonemptyText
    highlight: NotRequired[str]
    training: NotRequired[str]
    training_period: NotRequired[str]
    entry: NotRequired[str]


class ModelRow(TypedDict):
    number: RunnerNumber
    win: NotRequired[Probability]
    top_three: NotRequired[Probability]


class ArticleModel(TypedDict):
    note: NonemptyText
    runners: Annotated[list[ModelRow], Field(min_length=1)]


class ReviewSection(TypedDict):
    title: NonemptyText
    label: NonemptyText
    paragraphs: Annotated[list[NonemptyText], Field(min_length=1)]


class ArticleDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    slug: str = Field(max_length=120, pattern=ARTICLE_SLUG_PATTERN)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_label: NonemptyText
    race: NonemptyText
    title: NonemptyText
    description: NonemptyText
    summary: list[Bullet] = Field(min_length=1)
    start_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    conditions: NonemptyText | None = None
    body_title: NonemptyText | None = None
    paragraphs: list[NonemptyText] | None = None
    pace: list[Phase] | None = None
    variables: list[Bullet] | None = None
    picks: list[PickGroup] | None = None
    recommendation: Recommendation | None = None
    training_period: str | None = None
    runners: dict[RunnerNumber, Runner] | None = None
    model: ArticleModel | None = None
    review: list[ReviewSection] | None = None


def validate_article_json(raw: bytes) -> dict:
    if len(raw) > MAX_ARTICLE_BYTES:
        raise ValueError("원고 크기는 256 KiB 이하여야 합니다.")
    try:
        content = json.loads(raw)
        document = ArticleDocument.model_validate(content)
    except ValidationError as error:
        field = ".".join(str(part) for part in error.errors()[0]["loc"])
        raise ValueError(f"원고 형식이 올바르지 않습니다 ({field or '원고'}).") from None
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("원고를 읽을 수 없습니다.") from None
    try:
        date.fromisoformat(document.date)
    except ValueError:
        raise ValueError("경주일을 확인해 주세요.") from None
    if document.model_dump(exclude_unset=True) != content:
        raise ValueError("원고 형식에 정의되지 않은 항목이 있습니다.")
    serialized = json.dumps(content, ensure_ascii=False)
    try:
        serialized.encode("utf-8")
    except UnicodeError:
        raise ValueError("원고에 올바르지 않은 문자가 있습니다.") from None
    if _THIRD_PARTY_DATA.search(serialized):
        raise ValueError("발행할 수 없는 외부 명칭이나 인기도 데이터가 포함되어 있습니다.")
    if not document.review and not (
        document.start_time and document.conditions and document.body_title
        and document.paragraphs and document.pace and document.runners
    ):
        raise ValueError(
            "사전 분석의 출발 시각, 경주 조건, 본문, 예상 전개, 출전마를 입력해 주세요."
        )
    for group in document.picks or ():
        if any(pick["number"] not in (document.runners or {}) for pick in group["horses"]):
            raise ValueError("관심마 번호에 해당하는 상세 기록이 없습니다.")
    if document.recommendation:
        _validate_recommendation(document, document.recommendation)
    return content


def _validate_recommendation(document: ArticleDocument, recommendation: Recommendation) -> None:
    if document.review or document.picks:
        raise ValueError("추천 5두 형식을 사용할 때는 경주 복기와 기존 관심마 항목을 비워 주세요.")
    phases = document.pace or []
    if len(phases) != 3 or any(
        not item["phase"].startswith(phase) or not item["text"].strip()
        for item, phase in zip(phases, ("초반", "중반", "직선"), strict=True)
    ):
        raise ValueError("예상 전개를 초반, 중반, 직선 순서로 입력해 주세요.")
    final = recommendation["final"]
    extras = recommendation.get("extras", [])
    numbers = [pick["number"] for pick in [*final, *extras]]
    if len(set(numbers)) != len(numbers) or not set(numbers) <= (document.runners or {}).keys():
        raise ValueError("추천마와 추가마에는 출전마에 등록된 서로 다른 마번을 입력해 주세요.")
    centers = [pick["center"] for pick in final if "center" in pick]
    if len(centers) > 2 or ({"우승 1순위", "축"}.intersection(centers) and len(centers) != 1):
        raise ValueError("우승 1순위는 1두, 주요 우승 후보는 최대 2두까지 표시해 주세요.")
    if len(extras) > 1 and len(centers) != 2:
        raise ValueError("주요 우승 후보를 2두 표시한 경우에 추가마를 2두까지 넣을 수 있습니다.")


def load_article_files(paths: list[Path]) -> dict[str, dict]:
    articles = {}
    for path in paths:
        try:
            with path.open("rb") as source:
                raw = source.read(MAX_ARTICLE_BYTES + 1)
            content = validate_article_json(raw)
            if content["slug"] in articles:
                raise ValueError("한 번의 발행 요청에 같은 주소가 두 번 들어 있습니다.")
            articles[content["slug"]] = content
        except (ValueError, OSError) as error:
            raise ValueError(f"{path.name}: {error}") from None
    return articles


def publish_articles(
    session: Session, articles: dict[str, dict], *, replace: bool = False,
) -> None:
    insert = {
        "postgresql": postgres_insert, "sqlite": sqlite_insert,
    }[session.get_bind().dialect.name]
    table = RaceArticle.__table__
    rows = [
        {
            "slug": slug,
            "race_date": date.fromisoformat(content["date"]),
            "start_time": time.fromisoformat(content["start_time"])
            if content.get("start_time") else None,
            "content": content,
        }
        for slug, content in sorted(articles.items())
    ]
    statement = insert(table)
    if replace:
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.slug],
            set_={
                "race_date": statement.excluded.race_date,
                "start_time": statement.excluded.start_time,
                "content": statement.excluded.content,
                "updated_at": func.now(),
            },
            where=table.c.content.is_distinct_from(statement.excluded.content),
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=[table.c.slug])
    session.execute(statement, rows)

    stored = dict(session.execute(
        select(RaceArticle.slug, RaceArticle.content).where(RaceArticle.slug.in_(articles))
    ).all())
    for slug, content in articles.items():
        if stored.get(slug) != content:
            raise ValueError(
                f"{slug}: 저장된 글과 내용이 다릅니다. 수정하려면 --replace를 사용하세요."
            )


def run_publish_articles(paths: list[Path], *, replace: bool, dry_run: bool) -> int:
    try:
        articles = load_article_files(paths)
        if not dry_run:
            from horse_racing.db.session import SessionLocal

            with SessionLocal.begin() as session:
                publish_articles(session, articles, replace=replace)
    except ValueError as error:
        print(f"분석글 발행 실패: {error}", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("분석글 발행 실패: DB 연결과 분석글 마이그레이션 상태를 확인하세요.", file=sys.stderr)
        return 1
    print(f"분석글 {len(articles)}편 {'검사 완료' if dry_run else 'DB 저장 확인 완료'}")
    return 0

"""Structured copy for the bundled horse documentary layout."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from horse_racing.content_fields import (
    Caption,
    HttpsUrl,
    Label,
    NamedSlug,
    _Chapter,
    _Content,
    _Heading,
    _Paragraph,
    _StoryHorse,
    _StrictModel,
    _Video,
)


def _check_race_date(value: str) -> str:
    return date.fromisoformat(value).isoformat()


type _RaceDate = Annotated[
    str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(_check_race_date)
]
type _Place = Annotated[int, Field(ge=1, le=99)]


class _FinishPoint(_StrictModel):
    point: Label
    rank: _Place


class _Finish(_StrictModel):
    type: Literal["finish"]
    caption: Caption
    points: Annotated[list[_FinishPoint], Field(min_length=4, max_length=4)]


class _Milestone(_StrictModel):
    date: _RaceDate
    race_id: Annotated[int, Field(gt=0, le=2**31 - 1)]
    label: Label
    place: _Place
    result: Label


class _Milestones(_StrictModel):
    type: Literal["milestones"]
    title: Label
    races: Annotated[list[_Milestone], Field(min_length=1, max_length=20)]
    records_label: Label


class _RelatedArticle(_StrictModel):
    kind: Literal["article"]
    slug: NamedSlug
    label: Label


class _RelatedExternal(_StrictModel):
    kind: Literal["external"]
    url: HttpsUrl
    label: Label


type _RelatedLink = Annotated[_RelatedArticle | _RelatedExternal, Field(discriminator="kind")]


class _Related(_StrictModel):
    type: Literal["related"]
    title: Label
    links: Annotated[list[_RelatedLink], Field(min_length=1, max_length=10)]


class _Credits(_StrictModel):
    type: Literal["credits"]
    author: Label
    race_source: Label
    milestones_label: Label
    video_label: Label
    disclosure: Caption


type _DocumentaryBlock = Annotated[
    _Heading | _Paragraph | _Finish | _Milestones | _Related | _Credits,
    Field(discriminator="type"),
]


class _DocumentaryHorse(_StoryHorse):
    horse_id: Literal["0045769"]


class _DocumentaryVideo(_Video):
    duration_seconds: Annotated[int, Field(gt=0, le=24 * 60 * 60)]
    chapters: Annotated[list[_Chapter], Field(min_length=1, max_length=30)]


class DocumentaryDocument(_Content):
    kind: Literal["story"]
    slug: Literal["gangpungma"]
    layout: Literal["documentary"]
    horse: _DocumentaryHorse
    video: _DocumentaryVideo
    episode: Annotated[int, Field(ge=1, le=999)]
    blocks: Annotated[list[_DocumentaryBlock], Field(min_length=1, max_length=60)]

    @model_validator(mode="after")
    def check_sections(self) -> "DocumentaryDocument":
        types = [block.type for block in self.blocks]
        if any(types.count(section) > 1 for section in ("milestones", "related", "credits")):
            raise ValueError("주요 경주, 관련 글, 출처 고지는 각각 한 번만 사용할 수 있습니다.")
        if "credits" in types and "milestones" not in types:
            raise ValueError("출처 고지에서 연결하는 주요 경주 블록이 필요합니다.")
        return self

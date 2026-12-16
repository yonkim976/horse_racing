"""Structured copy for the published racing guide lessons."""

from typing import Annotated, Literal

from pydantic import Field, ValidatorFunctionWrapHandler, WrapValidator

from horse_racing.content_fields import (
    BodyText,
    Caption,
    Label,
    _Content,
    _Heading,
    _Paragraph,
    _StrictModel,
    _Table,
    _Video,
)


def _keep_inline_spacing(value: str, validate: ValidatorFunctionWrapHandler) -> str:
    # Segment boundaries may sit between words or around inline emphasis.
    validate(value)
    return value


type _InlineText = Annotated[BodyText, WrapValidator(_keep_inline_spacing)]
type _InternalPath = Annotated[
    str,
    Field(
        max_length=512,
        pattern=(
            r"^/[a-z0-9_-]+(?:/[a-z0-9_-]+)*"
            r"(?:\?[a-z0-9_-]+=[a-z0-9_-]+(?:&[a-z0-9_-]+=[a-z0-9_-]+)*)?$"
        ),
    ),
]


class _InlineSegment(_StrictModel):
    text: _InlineText
    strong: bool = False


class _RichParagraph(_StrictModel):
    type: Literal["rich_paragraph"]
    segments: Annotated[list[_InlineSegment], Field(min_length=1, max_length=30)]


class _LessonText(_StrictModel):
    type: Literal["lesson_text"]


class _Quiz(_StrictModel):
    type: Literal["quiz"]
    question: Caption
    answer: BodyText


class _LessonLink(_StrictModel):
    label: Label
    path: _InternalPath


class _Reference(_StrictModel):
    citation: Caption
    links: Annotated[list[_LessonLink], Field(min_length=1, max_length=10)]


type _LessonBlock = Annotated[
    _Heading | _Paragraph | _RichParagraph | _LessonText | _Table | _Quiz,
    Field(discriminator="type"),
]


class LessonDocument(_Content):
    kind: Literal["guide"]
    slug: Literal["1", "2", "3", "4", "5"]
    layout: Literal["lesson"]
    chapter: Label
    topic: Label
    text: BodyText
    video: _Video | None = None
    blocks: Annotated[list[_LessonBlock], Field(min_length=1, max_length=60)]
    reference: _Reference | None = None

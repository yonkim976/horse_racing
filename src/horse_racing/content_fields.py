"""Strict fields shared by Mapilog editorial layouts."""

import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

_MAX_VIDEO_SECONDS = 24 * 60 * 60
_HTML_OPENING = re.compile(r"<(?:/?[a-zA-Z]|[!?])")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_AUTHORITY = re.compile(
    rf"(?:{_HOST_LABEL}(?:\.{_HOST_LABEL})*\.?|\[[a-f0-9:.]+\])(?::[0-9]{{1,5}})?",
    re.ASCII | re.IGNORECASE,
)


def _plain_text(value: str) -> str:
    if _CONTROL.search(value) or _HTML_OPENING.search(value):
        raise ValueError("본문에는 HTML이나 제어 문자를 입력할 수 없습니다.")
    value = value.strip()
    if not value:
        raise ValueError("내용을 입력해 주세요.")
    return value


def _https_url(value: str) -> str:
    if (
        not value.lower().startswith("https://")
        or any(char.isspace() or char in '\\<>"' for char in value)
        or _CONTROL.search(value)
    ):
        raise ValueError("올바른 HTTPS 주소를 입력해 주세요.")
    try:
        address = urlsplit(value)
        valid = (
            len(address.netloc) <= 260
            and _AUTHORITY.fullmatch(address.netloc) is not None
            and address.port != 0
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("올바른 HTTPS 주소를 입력해 주세요.")
    return value


type Label = Annotated[str, Field(max_length=120), AfterValidator(_plain_text)]
type Caption = Annotated[str, Field(max_length=400), AfterValidator(_plain_text)]
type BodyText = Annotated[str, Field(max_length=6000), AfterValidator(_plain_text)]
type HttpsUrl = Annotated[str, Field(max_length=2048), AfterValidator(_https_url)]
type HorseId = Annotated[str, Field(pattern=r"^[0-9]{1,30}$")]
type NamedSlug = Annotated[str, Field(max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Source(_StrictModel):
    label: Label
    url: HttpsUrl


class _Heading(_StrictModel):
    type: Literal["heading"]
    text: Label


class _Paragraph(_StrictModel):
    type: Literal["paragraph"]
    text: BodyText


class _Image(_StrictModel):
    type: Literal["image"]
    url: HttpsUrl
    alt: Caption
    caption: Caption | None = None


class _Table(_StrictModel):
    type: Literal["table"]
    headers: Annotated[list[Label], Field(min_length=1, max_length=10)]
    rows: Annotated[
        list[Annotated[list[Caption], Field(max_length=10)]],
        Field(
            min_length=1,
            max_length=50,
        ),
    ]
    caption: Caption | None = None

    @model_validator(mode="after")
    def check_row_width(self) -> "_Table":
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("표의 각 행은 열 이름과 같은 개수의 값을 가져야 합니다.")
        return self


class _Quote(_StrictModel):
    type: Literal["quote"]
    text: BodyText
    attribution: Label | None = None


class _Race(_StrictModel):
    type: Literal["race"]
    race_id: Annotated[int, Field(gt=0, le=2**31 - 1)]
    label: Label


class _Horse(_StrictModel):
    type: Literal["horse"]
    horse_id: HorseId
    label: Label


type _Block = Annotated[
    _Heading | _Paragraph | _Image | _Table | _Quote | _Race | _Horse,
    Field(discriminator="type"),
]


class _Chapter(_StrictModel):
    seconds: Annotated[int, Field(ge=0, lt=_MAX_VIDEO_SECONDS)]
    title: Label


class _Video(_StrictModel):
    video_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{11}$")]
    duration_seconds: Annotated[int, Field(gt=0, le=_MAX_VIDEO_SECONDS)] | None = None
    chapters: Annotated[list[_Chapter], Field(max_length=30)] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_chapter_times(self) -> "_Video":
        seconds = [chapter.seconds for chapter in self.chapters]
        if any(left >= right for left, right in zip(seconds, seconds[1:], strict=False)):
            raise ValueError("영상 타임코드는 초 단위로 오름차순이어야 합니다.")
        if seconds and self.duration_seconds is not None and seconds[-1] >= self.duration_seconds:
            raise ValueError("영상 타임코드는 영상 길이보다 짧아야 합니다.")
        return self


class _StoryHorse(_StrictModel):
    horse_id: HorseId
    name: Label


class _Content(_StrictModel):
    title: Label
    summary: Caption
    blocks: Annotated[list[_Block], Field(min_length=1, max_length=60)]
    sources: Annotated[list[_Source], Field(max_length=20)] = Field(default_factory=list)

"""Validate structured editorial copy before local preview or storage."""

import json
import re
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, ValidationError

from horse_racing.content_chart import ChartDocument
from horse_racing.content_documentary import DocumentaryDocument
from horse_racing.content_fields import (
    NamedSlug,
    _Content,
    _Source,
    _StoryHorse,
    _Video,
)
from horse_racing.content_lessons import LessonDocument

MAX_CONTENT_BYTES = 256 * 1024


class _Story(_Content):
    kind: Literal["story"]
    slug: NamedSlug
    horse: _StoryHorse
    video: _Video


class _Guide(_Content):
    kind: Literal["guide"]
    slug: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,8}$")]
    video: _Video | None = None


class _Note(_Content):
    kind: Literal["note"]
    slug: NamedSlug
    sources: Annotated[list[_Source], Field(min_length=1, max_length=20)]


_DOCUMENT = TypeAdapter(Annotated[_Guide | _Story | _Note, Field(discriminator="kind")])


_LAYOUTS = {
    "lesson": TypeAdapter(LessonDocument),
    "documentary": TypeAdapter(DocumentaryDocument),
    "section-chart": TypeAdapter(ChartDocument),
}


class _DuplicateKey(ValueError):
    pass


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for field, value in pairs:
        if field in result:
            raise _DuplicateKey
        result[field] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("JSON 숫자 형식이 올바르지 않습니다.")


def validate_content_json(raw: bytes) -> dict:
    """Read UTF-8 JSON and return normalized, JSON-serializable editorial data."""
    if len(raw) > MAX_CONTENT_BYTES:
        raise ValueError("콘텐츠 원고 크기는 256 KiB 이하여야 합니다.")
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except _DuplicateKey:
        raise ValueError("콘텐츠 원고에 중복된 JSON 키가 있습니다.") from None
    except (ValueError, RecursionError):
        raise ValueError("콘텐츠 원고를 UTF-8 JSON으로 읽을 수 없습니다.") from None

    adapter = _DOCUMENT
    if isinstance(payload, dict) and "layout" in payload:
        layout = payload["layout"]
        if not isinstance(layout, str) or layout not in _LAYOUTS:
            raise ValueError("콘텐츠 원고 형식이 올바르지 않습니다 (layout).")
        adapter = _LAYOUTS[layout]
    try:
        document = adapter.validate_python(payload)
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False, include_url=False)[0]
        field = ".".join(
            str(part) if re.fullmatch(r"[a-z0-9_]{1,30}", str(part)) else "?"
            for part in issue["loc"]
        )
        raise ValueError(f"콘텐츠 원고 형식이 올바르지 않습니다 ({field or '원고'}).") from None
    normalized = document.model_dump(mode="json", exclude_none=True)
    # The stored representation must also fit when validated again before publication.
    if (
        len(json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode())
        > MAX_CONTENT_BYTES
    ):
        raise ValueError("정규화한 콘텐츠 원고 크기는 256 KiB 이하여야 합니다.")
    return normalized

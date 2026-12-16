import json
import re
from pathlib import Path

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
from pydantic import ValidationError

from horse_racing.content_document import validate_content_json
from horse_racing.content_lessons import LessonDocument
from horse_racing.web.home_media import RACING_GUIDES

_WEB = Path(__file__).resolve().parents[1] / "src" / "horse_racing" / "web"


def _lesson_file(number: int) -> Path:
    return _WEB / "data" / "editorial" / "guide" / f"{number}.json"


def _lesson_payload(number: int) -> dict:
    return json.loads(_lesson_file(number).read_bytes())


@pytest.fixture
def lesson_template():
    environment = Environment(
        loader=ChoiceLoader(
            [
                DictLoader(
                    {
                        "base.html": "{% block content %}{% endblock %}",
                    }
                ),
                FileSystemLoader(_WEB / "templates"),
            ]
        ),
        autoescape=True,
    )
    return environment.get_template("racing_guide/lesson.html")


@pytest.mark.parametrize("guide", RACING_GUIDES, ids=[str(g.number) for g in RACING_GUIDES])
def test_migrated_lesson_preserves_metadata_and_markup(lesson_template, guide):
    document = validate_content_json(_lesson_file(guide.number).read_bytes())
    assert validate_content_json(json.dumps(document).encode()) == document
    lesson = LessonDocument.model_validate(document)
    assert lesson.slug == str(guide.number)
    assert lesson.chapter == guide.chapter
    assert lesson.topic == guide.topic
    assert lesson.title == guide.title
    assert lesson.summary == guide.teaser
    assert lesson.text == guide.text
    assert (lesson.video.video_id if lesson.video else None) == guide.video_id

    context = {
        "guide": guide,
        "guides": RACING_GUIDES,
        "record_path": "/races/26962" if guide.number in (2, 3, 4, 5) else None,
    }
    fallback = lesson_template.render(**context)
    migrated = lesson_template.render(**context, document=document)
    assert re.sub(r">\s+<", "><", migrated).strip() == re.sub(r">\s+<", "><", fallback).strip()


def test_lesson_template_renders_edited_copy(lesson_template):
    payload = _lesson_payload(3)
    payload["text"] = "편집한 설명"
    payload["blocks"][-1]["answer"] = "편집한 퀴즈 답"
    payload["reference"]["links"][0]["path"] = "/races/42"
    document = LessonDocument.model_validate(payload).model_dump(mode="json", exclude_none=True)

    rendered = lesson_template.render(guide=RACING_GUIDES[2], document=document)
    assert "<p>편집한 설명</p>" in rendered
    assert "<p>편집한 퀴즈 답</p>" in rendered
    assert 'href="/races/42"' in rendered


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("slug", "6"),
        ("layout", "article"),
        ("blocks", [{"type": "quote", "text": "인용"}]),
        ("blocks", [{"type": "quiz", "question": "퀴즈", "answer": "<strong>답</strong>"}]),
        ("blocks", [{"type": "rich_paragraph", "segments": [{"text": "<b>본문</b>"}]}]),
        ("blocks", [{"type": "rich_paragraph", "segments": [{"text": "본문", "strong": "yes"}]}]),
        ("blocks", [{"type": "table", "headers": ["하나", "둘"], "rows": [["하나"]]}]),
    ],
)
def test_rejects_invalid_lesson_fields(field, value):
    payload = _lesson_payload(1)
    payload[field] = value
    with pytest.raises(ValidationError, match=field):
        LessonDocument.model_validate(payload)


@pytest.mark.parametrize(
    "path", ["//example.com", "javascript:action", "/\\example.com", "/races\n"]
)
def test_rejects_unsafe_reference_paths(path):
    payload = _lesson_payload(1)
    payload["reference"]["links"][0]["path"] = path
    with pytest.raises(ValidationError, match="path"):
        LessonDocument.model_validate(payload)

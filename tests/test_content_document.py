import json
from pathlib import Path

import pytest

from horse_racing.content_document import MAX_CONTENT_BYTES, validate_content_json

_EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "editorial"


def _validate(document: dict) -> dict:
    return validate_content_json(json.dumps(document, ensure_ascii=False).encode())


@pytest.fixture
def guide() -> dict:
    return {
        "kind": "guide",
        "slug": "12",
        "title": "경주 기록 읽기",
        "summary": "기록표에 나오는 용어를 살펴봅니다.",
        "blocks": [{"type": "paragraph", "text": "경주 기록을 비교합니다."}],
    }


@pytest.mark.parametrize("kind", ["guide", "story", "note"])
def test_examples_are_valid_and_round_trip(kind):
    document = validate_content_json((_EXAMPLES / f"{kind}.json").read_bytes())
    assert document["kind"] == kind
    assert "예시" in document["title"]
    assert _validate(document) == document


def test_normalizes_plain_text_and_optional_fields(guide):
    guide["summary"] = "  한국 경마 기록\n"
    guide["video"] = None
    guide["blocks"][0]["text"] = "\n  첫 문장\n둘째 문장  \n"
    document = _validate(guide)
    assert document["summary"] == "한국 경마 기록"
    assert document["blocks"][0]["text"] == "첫 문장\n둘째 문장"
    assert document["sources"] == []
    assert "video" not in document


@pytest.mark.parametrize(
    "raw",
    [
        b'{"kind":"guide", "kind":"note"}',
        b'{"blocks":[{"type":"paragraph", "text":"one", "text":"two"}]}',
        b'{"url":"one", "u\\u0072l":"two"}',
    ],
)
def test_rejects_duplicate_json_keys(raw):
    with pytest.raises(ValueError, match="중복"):
        validate_content_json(raw)


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b"{}" * 2,
        "{}".encode("utf-16"),
        b'{"bad": NaN}',
        b"[" * 5000 + b"]" * 5000,
        b" " * (MAX_CONTENT_BYTES + 1),
    ],
)
def test_rejects_invalid_or_oversized_json(raw):
    with pytest.raises(ValueError):
        validate_content_json(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("kind", "article"),
        ("slug", 12),
        ("slug", "0"),
        ("slug", "012"),
        ("slug", "-12"),
        ("slug", "12\n"),
        ("title", "  "),
        ("title", "가" * 121),
        ("summary", "\\<i>기록표"),
        ("summary", "제어\u0000문자"),
        ("summary", "잘못된 \ud800 코드 포인트"),
        ("blocks", []),
        ("blocks", [{"type": "paragraph", "text": False}]),
        ("blocks", [{"type": "paragraph", "text": "본문", "html": "<em>태그</em>"}]),
        ("blocks", [{"type": "html", "text": "<script>태그</script>"}]),
        ("blocks", [{"type": "race", "race_id": "12", "label": "경주"}]),
        ("blocks", [{"type": "horse", "horse_id": 12, "label": "마필"}]),
        ("blocks", [{"type": "table", "headers": ["하나", "둘"], "rows": [["하나"]]}]),
        ("unknown", "미정의"),
    ],
)
def test_rejects_invalid_fields(guide, field, value):
    guide[field] = value
    escaped_json = json.dumps(guide).encode()
    with pytest.raises(ValueError):
        validate_content_json(escaped_json)


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,sample",
        "//example.com/source",
        "http://example.com/source",
        "https:example.com/source",
        "https://user:password@example.com/source",
        "https://example.com\\@other.example/source",
        "https://example.com:65536/source",
        "https://example%2ecom/source",
        "https://example..com/source",
        "https://example.com\n/source",
        "https://example.com/<img>",
    ],
)
@pytest.mark.parametrize("field", ["image", "source"])
def test_rejects_unsafe_image_and_source_urls(guide, url, field):
    if field == "image":
        guide["blocks"] = [{"type": "image", "url": url, "alt": "경주로"}]
    else:
        guide["sources"] = [{"label": "출처", "url": url}]
    with pytest.raises(ValueError, match="url"):
        _validate(guide)


@pytest.mark.parametrize("slug", ["Bad-Slug", "../note", "two--words", "-leading", "trailing-"])
def test_rejects_invalid_named_slugs(guide, slug):
    guide.update(kind="note", slug=slug, sources=[{"label": "기록", "url": "https://example.com"}])
    with pytest.raises(ValueError, match="slug"):
        _validate(guide)


def test_requires_a_source_for_notes(guide):
    guide.update(kind="note", slug="sample", sources=[])
    with pytest.raises(ValueError, match="sources"):
        _validate(guide)


@pytest.mark.parametrize("field", ["video", "horse"])
def test_requires_horse_and_video_for_stories(field):
    story = validate_content_json((_EXAMPLES / "story.json").read_bytes())
    del story[field]
    with pytest.raises(ValueError, match=field):
        _validate(story)


@pytest.mark.parametrize(
    "changes",
    [
        {"video_id": "too-short"},
        {"video_id": "https://youtu.be/SAMPLE00000"},
        {"duration_seconds": 0},
        {"duration_seconds": 2.0},
        {"chapters": [{"seconds": -1, "title": "음수"}]},
        {"chapters": [{"seconds": "0", "title": "문자열"}]},
        {"chapters": [{"seconds": True, "title": "불리언"}]},
        {"chapters": [{"seconds": 36, "title": "먼저"}, {"seconds": 0, "title": "나중"}]},
        {"chapters": [{"seconds": 0, "title": "첫 항목"}, {"seconds": 0, "title": "중복"}]},
        {"chapters": [{"seconds": 98, "title": "영상 끝"}]},
    ],
)
def test_rejects_invalid_video_metadata(guide, changes):
    guide["video"] = {"video_id": "SAMPLE00000", "duration_seconds": 98, **changes}
    with pytest.raises(ValueError, match="video"):
        _validate(guide)


def test_accepts_guide_video_and_labeled_sources(guide):
    guide["sources"] = [{"label": " 기록 ", "url": "https://example.com/data?id=1&tab=결과#표"}]
    guide["video"] = {"video_id": "SAMPLE00000"}
    document = _validate(guide)
    assert document["video"] == {"video_id": "SAMPLE00000", "chapters": []}
    assert document["sources"][0]["label"] == "기록"


def test_compact_draft_must_still_fit_after_default_fields_are_added(guide):
    guide["blocks"] = [{"type": "paragraph", "text": "x" * 6000} for _ in range(43)]
    guide["blocks"].append({"type": "paragraph", "text": ""})
    size = len(json.dumps(guide, ensure_ascii=False, separators=(",", ":")).encode())
    guide["blocks"][-1]["text"] = "x" * (MAX_CONTENT_BYTES - size)
    raw = json.dumps(guide, ensure_ascii=False, separators=(",", ":")).encode()
    assert len(raw) == MAX_CONTENT_BYTES
    with pytest.raises(ValueError, match="256 KiB"):
        validate_content_json(raw)

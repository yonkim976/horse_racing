import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape

from horse_racing.content_document import validate_content_json
from horse_racing.web.horse_stories import HORSE_STORIES

_WEB_ROOT = Path(__file__).resolve().parents[1] / "src" / "horse_racing" / "web"
_SEED = _WEB_ROOT / "data/editorial/story/gangpungma.json"
_BASE = """<!doctype html>
<title>{% block title %}{% endblock %}</title>
<meta name="description" content="{% block meta_description %}{% endblock %}">
{% if share_image %}<meta property="og:image" content="{{ share_image[0] }}">{% endif %}
{% block extra_head %}{% endblock %}
<body class="{% block body_class %}{% endblock %}">
<main>{% block content %}{% endblock %}</main>
</body>"""


@pytest.fixture
def payload():
    return json.loads(_SEED.read_bytes())


@pytest.fixture
def detail():
    environment = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"base.html": _BASE, "mobile/base.html": _BASE}),
                FileSystemLoader(_WEB_ROOT / "templates"),
            ]
        ),
        autoescape=select_autoescape(["html"]),
    )
    return environment.get_template("stories/detail.html")


def _validate(payload):
    return validate_content_json(json.dumps(payload, ensure_ascii=False).encode())


def _block(payload, block_type):
    return next(block for block in payload["blocks"] if block["type"] == block_type)


def test_seed_matches_bundled_story_metadata(payload):
    story = HORSE_STORIES[0]
    document = validate_content_json(_SEED.read_bytes())
    assert document == payload
    assert document == _validate(document)
    assert document["slug"] == story.slug
    assert document["episode"] == story.episode
    assert document["title"] == story.title
    assert document["summary"] == story.summary
    assert document["horse"] == {"horse_id": story.horse_id, "name": story.name}
    assert [
        (chapter["seconds"], chapter["title"]) for chapter in document["video"]["chapters"]
    ] == list(story.chapters)
    assert document["video"]["video_id"] == story.video_id
    minutes, seconds = divmod(document["video"]["duration_seconds"], 60)
    assert f"{minutes}분 {seconds}초" == story.duration


def test_seed_keeps_bundled_documentary_markup(detail):
    context = {"story": HORSE_STORIES[0], "mobile_view": False}
    fallback = detail.render(**context)
    migrated = detail.render(**context, document=validate_content_json(_SEED.read_bytes()))

    # Template indentation and blank lines do not affect the rendered DOM.
    assert re.sub(r">\s+<", "><", migrated) == re.sub(r">\s+<", "><", fallback)
    html = BeautifulSoup(migrated, "html.parser")
    assert len(html.select(".story-results a[href^='/races/']")) == 7
    assert len(html.select(".story-chapters a")) == 9


def test_documentary_renders_edits_and_optional_sources(detail, payload):
    _block(payload, "heading")["text"] = "개정한 소제목 & 기록"
    _block(payload, "finish")["points"][0]["rank"] = 13
    _block(payload, "milestones")["races"][0]["label"] = "다시 읽는 첫 승"
    _block(payload, "related")["links"][0]["slug"] = "2026-12-06-seoul-8r"
    _block(payload, "credits")["disclosure"] = "재현 이미지 안내를 수정했습니다."
    payload["sources"] = [{"label": "원문 자료", "url": "https://example.com/data?a=1&b=2"}]
    html = BeautifulSoup(
        detail.render(story=HORSE_STORIES[0], document=_validate(payload), mobile_view=True),
        "html.parser",
    )
    assert html.select_one(".story-text h2").get_text() == "개정한 소제목 & 기록"
    assert html.select_one(".story-finish li strong").get_text() == "13위"
    assert html.select_one(".story-results a strong").get_text() == "다시 읽는 첫 승"
    assert html.select_one(".story-related a")["href"] == "/articles/2026-12-06-seoul-8r"
    assert html.select_one("footer p:last-child").get_text() == "재현 이미지 안내를 수정했습니다."
    source = html.select_one("[aria-labelledby='documentary-sources'] a")
    assert source["href"] == payload["sources"][0]["url"]
    assert source["target"] == "_blank"
    assert source["rel"] == ["noopener", "noreferrer"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("slug", "other-horse"),
        ("horse", {"horse_id": "0045770", "name": "강풍마"}),
        ("layout", "unsupported"),
        ("episode", True),
        ("blocks", [{"type": "html", "text": "<script>unsafe</script>"}]),
        ("blocks", [{"type": "table", "headers": ["기록"], "rows": [["1:16.0"]]}]),
        ("blocks", [{"type": "paragraph", "text": "<p>원고</p>"}]),
    ],
)
def test_documentary_rejects_unsupported_identity_and_fields(payload, field, value):
    payload[field] = value
    with pytest.raises(ValueError):
        _validate(payload)


@pytest.mark.parametrize(
    ("link_index", "field", "value"),
    [
        (0, "slug", "../racing-guide"),
        (0, "slug", "https://example.com"),
        (0, "slug", "2026-12-06-seoul-9r?next=/"),
        (1, "url", "//youtu.be/gfykA0bELxE"),
        (1, "url", "javascript:alert(1)"),
        (1, "url", "https://example.com\\@youtu.be/gfykA0bELxE"),
        (1, "url", "https://user:pass@youtu.be/gfykA0bELxE"),
    ],
)
def test_documentary_rejects_unsafe_related_links(payload, link_index, field, value):
    _block(payload, "related")["links"][link_index][field] = value
    with pytest.raises(ValueError, match=field):
        _validate(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [("race_id", True), ("race_id", 0), ("race_id", "../12757"), ("date", "2026-02-30")],
)
def test_documentary_rejects_invalid_milestone_data(payload, field, value):
    _block(payload, "milestones")["races"][0][field] = value
    with pytest.raises(ValueError, match=field):
        _validate(payload)

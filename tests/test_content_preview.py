from horse_racing.content_preview import render_preview


def test_preview_renders_nested_content_as_inert_text():
    html = render_preview(
        {
            "title": '<script>alert("x")</script>',
            "blocks": [{"type": "paragraph", "text": "첫 줄\n둘째 줄"}],
            "links": [{"url": 'javascript:alert("x")', "label": "링크"}],
            "video": {"chapters": [{"time": "00:30", "title": "시작"}]},
        }
    )
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert "<script" not in html
    assert "javascript:alert(&quot;x&quot;)" in html
    assert "<a " not in html
    assert "첫 줄\n둘째 줄" in html
    assert "영상 챕터" in html and "00:30" in html
    assert "운영 페이지 디자인은 별도의 3단계" in html
    assert '<html lang="ko">' in html
    assert "<iframe" not in html and "<img" not in html


def test_preview_escapes_keys_and_handles_empty_values():
    html = render_preview({"<img src=x>": None, "blocks": [], "extra": {}})
    assert "&lt;img src=x&gt;" in html
    assert "<img" not in html
    assert html.count("없음") == 3

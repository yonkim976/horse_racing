"""Render a self-contained, read-only preview of a content document."""

from html import escape
from typing import Any

_LABELS = {
    "title": "제목",
    "subtitle": "부제",
    "summary": "요약",
    "description": "설명",
    "body": "본문",
    "blocks": "본문 블록",
    "type": "유형",
    "text": "내용",
    "content": "내용",
    "heading": "소제목",
    "url": "주소",
    "links": "링크",
    "link": "링크",
    "label": "표시 이름",
    "chapters": "영상 챕터",
    "timestamp": "시각",
    "time": "시각",
    "video": "영상",
    "videos": "영상",
    "kind": "종류",
    "slug": "슬러그",
    "horse": "마필",
    "horse_id": "마필 ID",
    "name": "이름",
    "video_id": "영상 ID",
    "duration_seconds": "영상 길이(초)",
    "seconds": "시각(초)",
    "alt": "대체 텍스트",
    "caption": "설명",
    "headers": "표 머리글",
    "rows": "표 행",
    "attribution": "인용 출처",
    "race_id": "경주 ID",
    "source": "출처",
    "sources": "출처",
    "tags": "태그",
    "status": "상태",
}


def _render(value: Any) -> str:
    if isinstance(value, dict):
        if not value:
            return '<span class="empty">없음</span>'
        return (
            "<dl>"
            + "".join(
                f'<div class="field"><dt>{escape(_LABELS.get(str(key), str(key)))}</dt>'
                f"<dd>{_render(item)}</dd></div>"
                for key, item in value.items()
            )
            + "</dl>"
        )
    if isinstance(value, list):
        if not value:
            return '<span class="empty">없음</span>'
        return "<ol>" + "".join(f"<li>{_render(item)}</li>" for item in value) + "</ol>"
    if value is None:
        return '<span class="empty">없음</span>'
    if isinstance(value, bool):
        return "예" if value else "아니요"
    return f'<span class="value">{escape(str(value), quote=True)}</span>'


def render_preview(document: dict) -> str:
    """Return standalone HTML. Document data is displayed as text, never active markup."""
    if not isinstance(document, dict):
        raise TypeError("document must be a dictionary")
    return (
        """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>마필로그 원고 미리보기</title>
<style>
:root{color-scheme:light;font-family:system-ui,-apple-system,sans-serif;color:#18372b;background:#f2f7f3}
*{box-sizing:border-box}
body{margin:0}
header{background:#174b35;color:white;padding:1.5rem max(1rem,calc((100% - 900px)/2))}
h1{margin:0;font-size:1.5rem}
header p{margin:.5rem 0 0;line-height:1.6;color:#e1f0e6}
main{max-width:900px;margin:1.5rem auto;padding:0 1rem 3rem}
.notice{padding:1rem;border-left:4px solid #38865a;background:#e4f1e8;line-height:1.6}
.document{margin-top:1rem;background:white;border:1px solid #d8e8dc;border-radius:12px;
padding:clamp(1rem,3vw,2rem);overflow-wrap:anywhere}
dl{margin:0}
.field{padding:.7rem 0;border-bottom:1px solid #edf3ee}
.field:last-child{border-bottom:0}
dt{font-weight:700;color:#276b46;margin-bottom:.35rem}
dd{margin:0;line-height:1.7}
dd dl{padding-left:1rem;border-left:2px solid #d8e8dc}
ol{padding-left:1.5rem;margin:.4rem 0}
li{padding:.25rem 0}
.value{white-space:pre-wrap}
.empty{color:#73877a}
</style></head><body><header><h1>마필로그 원고 미리보기</h1>
<p>콘텐츠 내용을 확인하는 로컬 검토 화면</p></header>
<main><p class="notice">이 화면은 원고 확인용입니다.
실제 화면은 로컬 홈페이지에서 발행본으로 확인할 수 있습니다.
링크 주소는 안전을 위해 텍스트로 표시합니다.</p>
<section class="document" aria-label="원고 내용">"""
        + _render(document)
        + """
</section></main></body></html>"""
    )

"""Prepare a local review copy or match a saved revision to an approved copy."""

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

from horse_racing.content_document import MAX_CONTENT_BYTES, validate_content_json
from horse_racing.content_preview import render_preview
from horse_racing.web.editorial_catalog import EditorialCard, build_editorial_catalog
from horse_racing.web.editorial_layouts import LAYOUT_TEMPLATES, layout_context
from horse_racing.web.racing_data import load_data_stories
from horse_racing.web.seo import EditorialPage


def read_document(filename: str) -> dict:
    if filename == "-":
        return validate_content_json(sys.stdin.buffer.read(MAX_CONTENT_BYTES + 1))
    with Path(filename).open("rb") as stream:
        return validate_content_json(stream.read(MAX_CONTENT_BYTES + 1))


def sample_markers(doc: dict) -> list[str]:
    # These are known fixtures, not a substitute for checking sources.
    markers = []
    if doc["slug"] in {"999999999", "sample-horse-story", "sample-records-note"}:
        markers.append("slug")
    if doc["title"].startswith("[예시]"):
        markers.append("title")
    if doc.get("video", {}).get("video_id") == "SAMPLE00000":
        markers.append("video.video_id")
    if doc.get("horse", {}).get("horse_id") == "0000000":
        markers.append("horse.horse_id")

    def visit(item, path):
        if isinstance(item, list):
            for index, child in enumerate(item):
                visit(child, f"{path}[{index}]")
        elif isinstance(item, dict):
            host = (urlsplit(item.get("url", "")).hostname or "").rstrip(".")
            if host.endswith(".invalid") or host in {"example.org", "example.net", "example.com"}:
                markers.append(f"{path}.url")
            if item.get("race_id") == 2147483647 or item.get("horse_id") == "0000000":
                markers.append(f"{path}.id")
            for key, child in item.items():
                visit(child, f"{path}.{key}")

    for key in ("blocks", "sources"):
        visit(doc[key], key)
    return markers


def article_preview(doc: dict, card: EditorialCard, existing: str | None) -> str:
    # Use the shared article template without loading the app, analytics, or DB.
    web = Path("src/horse_racing/web")
    shell = Path(__file__).with_name("review-shell.html").read_text(encoding="utf-8")
    loader = ChoiceLoader([DictLoader({"base.html": shell}), FileSystemLoader(web / "templates")])
    layout = doc.get("layout")
    env = Environment(loader=loader, autoescape=True)
    template = env.get_template(LAYOUT_TEMPLATES.get(layout, "editorial/detail.html"))
    classes, css = {
        "lesson": ("guidebook", "racing-guide"),
        "documentary": ("horse-stories", "horse-stories"),
        "section-chart": ("racing-data-view", "racing-data"),
        None: ("editorial-detail-view", "editorial-detail"),
    }[layout]
    context = (
        layout_context(doc)
        if layout
        else {
            "editorial": EditorialPage(
                card.title, card.summary, card.label, card.href.rsplit("/", 1)[0]
            )
        }
    )
    html = template.render(
        **context,
        document=doc,
        mobile_view=False,
        next_guide=None,
        guides=build_editorial_catalog((), data_stories={}).guides,
        published_date=None,
        existing=existing,
        body_class=classes,
        url_for=lambda name: SimpleNamespace(path={"racing_data_index": "/racing-data"}[name]),
        detail_css=(web / f"static/css/{css}.css").read_text(encoding="utf-8"),
    )
    page = BeautifulSoup(html, "html.parser")
    for image in page.select("img"):
        if image.get("src") == "/static/images/stories/gangpungma.jpg":
            data = (web / "static/images/stories/gangpungma.jpg").read_bytes()
            image["src"] = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
        else:
            image.decompose()
    for link in page.select("a[href]"):
        if not link["href"].startswith("#"):
            del link["href"]
    return str(page)


def review(args: argparse.Namespace) -> dict:
    doc = read_document(args.file)
    canonical = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    if args.expect_sha256 is not None and args.expect_sha256 != digest:
        raise ValueError("검토본과 원고가 다릅니다. 발행을 중단하고 차이를 검토하세요.")

    card = EditorialCard(doc["kind"], doc["slug"], doc["title"], doc["summary"])
    catalog = build_editorial_catalog((), data_stories=load_data_stories())
    bundled = (*catalog.guides, *catalog.stories, *catalog.notes)
    existing = next((c.title for c in bundled if c.href == card.href), None)
    markers = sample_markers(doc)
    result = {
        "kind": card.kind,
        "slug": card.slug,
        "path": card.href,
        "sha256": digest,
        "bundled_title_at_path": existing,
        "sample_markers": markers,
    }
    if args.release_check and markers:
        raise ValueError("예제 값을 확인하세요. " + ", ".join(markers))
    if args.output_dir is not None:
        folder = args.output_dir
        article = article_preview(doc, card, existing)
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, content in (
            ("document.json", canonical),
            ("article.html", article),
            ("preview.html", render_preview(doc)),
            ("review.json", json.dumps(result, ensure_ascii=False, indent=2)),
        ):
            with (folder / name).open("x", encoding="utf-8") as out:
                out.write(content)
        result["directory"] = str(folder.resolve())
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="마필로그 원고 검수 전용 · DB와 네트워크 미사용")
    parser.add_argument("file", help="UTF-8 원고 JSON 파일 또는 표준 입력(-)")
    parser.add_argument("--output-dir", type=Path, help="아직 없는 검토 폴더")
    parser.add_argument("--expect-sha256", help="검토 때 기록한 정규화 원고 SHA-256과 비교")
    parser.add_argument("--release-check", action="store_true", help="예제 값이 남으면 실패")
    try:
        result = review(parser.parse_args())
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

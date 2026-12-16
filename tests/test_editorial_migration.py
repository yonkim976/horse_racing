"""Regression checks for the seven bundled articles moved into editorial storage."""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from test_dashboard import seeded_session

from horse_racing import content_store
from horse_racing.content_document import validate_content_json
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import Horse
from horse_racing.web.app import create_app
from horse_racing.web.editorial_reader import EditorialReader

ROOT = Path(__file__).resolve().parents[1] / "src/horse_racing/web/data/editorial"
ORIGIN = "https://mapilog.xyz"
PHONE = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
SECTIONS = {"guide": "racing-guide", "story": "stories", "note": "racing-data"}
EXPECTED = {
    *(("guide", str(i)) for i in range(1, 6)),
    ("story", "gangpungma"),
    ("note", "seoul-1200m-section-times"),
}


def norm(value):
    return " ".join(value.split())


def soup(response):
    assert response.status_code == 200
    return BeautifulSoup(response.text, "html.parser")


def documents():
    files = sorted(ROOT.glob("*/*.json"))
    docs = [validate_content_json(path.read_bytes()) for path in files]
    assert {(d["kind"], d["slug"]) for d in docs} == EXPECTED
    assert len(docs) == 7
    return docs


def path_for(doc):
    return f"/{SECTIONS[doc['kind']]}/{doc['slug']}"


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.delenv("MAPILOG_EDITORIAL_SQLITE_PATH", raising=False)
    monkeypatch.delenv("MAPILOG_EDITORIAL_ENABLED", raising=False)
    factory = seeded_session(tmp_path)
    with factory.begin() as session:
        horse = session.query(Horse).filter_by(kra_horse_id="003001").one()
        horse.kra_horse_id = "0045769"
        horse.name_ko = "강풍마"
    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'editorial-migration.db'}")
    content_store.metadata.create_all(engine)
    editorial_factory = sessionmaker(engine)
    docs = documents()
    with editorial_factory.begin() as session:
        for doc in docs:
            content_store.save_draft(session, doc, expected_version=0)
            content_store.publish(session, doc["kind"], doc["slug"], revision=1, expected_version=1)
    with (
        TestClient(create_app(factory), base_url=ORIGIN) as original,
        TestClient(
            create_app(factory, editorial_reader=EditorialReader(editorial_factory, ttl_seconds=0)),
            base_url=ORIGIN,
        ) as migrated,
    ):
        yield original, migrated, editorial_factory, docs
    engine.dispose()


@pytest.mark.parametrize("headers", [{}, PHONE], ids=["desktop", "mobile"])
def test_original_article_content_and_metadata_survive_migration(clients, headers):
    original, migrated, _, docs = clients
    for doc in docs:
        path = path_for(doc)
        before = soup(original.get(path, headers=headers))
        after = soup(migrated.get(path, headers=headers))
        assert norm(before.h1.get_text(" ")) == norm(after.h1.get_text(" ")), path
        for selector in (
            "title",
            'meta[name="description"]',
            'link[rel="canonical"]',
            'meta[property="og:title"]',
            'meta[property="og:description"]',
            'meta[property="og:type"]',
        ):
            old, new = before.select_one(selector), after.select_one(selector)
            assert (old is None) == (new is None), (path, selector)
            if old:
                assert norm(old.get("content", old.get("href", old.get_text()))) == norm(
                    new.get("content", new.get("href", new.get_text()))
                ), (path, selector)
        assert (
            before.select_one('script[type="application/ld+json"]').string
            == after.select_one('script[type="application/ld+json"]').string
        )
        assert before.select('meta[property^="og:"]') == after.select('meta[property^="og:"]')
        assert norm(before.main.get_text(" ")) == norm(after.main.get_text(" ")), path
        # Compare the complete tag sequence, including details/summary, meter scale
        # and values, link targets, cover images, accessible labels and CSS classes.
        assert [(el.name, el.attrs) for el in before.main.find_all()] == [
            (el.name, el.attrs) for el in after.main.find_all()
        ], path


@pytest.mark.parametrize("headers", [{}, PHONE], ids=["desktop", "mobile"])
def test_catalog_and_related_pages_survive_migration(clients, headers):
    original, migrated, _, docs = clients
    paths = ["/", "/racing-guide", "/stories", "/racing-data", "/articles", "/horses/0045769"]
    for page in paths:
        old, new = (
            soup(original.get(page, headers=headers)),
            soup(migrated.get(page, headers=headers)),
        )
        for doc in docs:
            target = path_for(doc)
            old_links = old.select(f'a[href="{target}"]')
            if old_links:
                new_links = new.select(f'a[href="{target}"]')
                assert new_links, (page, target)
                assert doc["title"] in norm(new.get_text(" ")), (page, target)
    old_xml, new_xml = original.get("/sitemap.xml").text, migrated.get("/sitemap.xml").text
    for doc in docs:
        location = ORIGIN + path_for(doc) + "</loc>"
        assert old_xml.count(location) == new_xml.count(location) == 1


def test_new_published_titles_replace_bundled_content(clients):
    _, migrated, factory, docs = clients
    for index, doc in enumerate(docs):
        revised = dict(doc, title=f"검증용 변경 제목 {index}")
        # Exercise the same validation boundary as imported JSON.
        revised = validate_content_json(json.dumps(revised, ensure_ascii=False).encode())
        with factory.begin() as session:
            content_store.save_draft(session, revised, expected_version=2)
            content_store.publish(session, doc["kind"], doc["slug"], revision=2, expected_version=3)
    for headers in ({}, PHONE):
        for index, doc in enumerate(docs):
            title = f"검증용 변경 제목 {index}"
            path = path_for(doc)
            assert soup(migrated.get(path, headers=headers)).h1.get_text(strip=True) == title
            listing = soup(migrated.get("/" + SECTIONS[doc["kind"]], headers=headers))
            assert title in listing.get_text(" ") and listing.select_one(f'a[href="{path}"]')


def test_chart_edits_survive_detail_and_index_rendering(clients):
    _, migrated, factory, docs = clients
    doc = next(d for d in docs if d["kind"] == "note")
    doc["chart"]["rows"][2]["gap"] = 1.23
    doc["stat"]["value"] = "1.23초"
    doc["blocks"][0]["paragraphs"][0] = "본문 수정 확인"
    with factory.begin() as session:
        content_store.save_draft(session, doc, expected_version=2)
        content_store.publish(session, doc["kind"], doc["slug"], revision=2, expected_version=3)
    detail = soup(migrated.get(path_for(doc)))
    listing = soup(migrated.get("/racing-data"))
    for page in (listing, detail):
        assert page.select_one('.is-highlighted meter[value="1.23"][max="2"]')
        assert "1.23초" in page.get_text()
        assert page.select_one('time[datetime="2026-12-07"]')
    assert "본문 수정 확인" in detail.get_text()
    with factory.begin() as session:
        content_store.unpublish(session, doc["kind"], doc["slug"], expected_version=4)
    restored = soup(migrated.get(path_for(doc)))
    assert restored.select_one('.is-highlighted meter[value="1.69"]')
    assert "본문 수정 확인" not in restored.get_text()


@pytest.mark.parametrize(
    "field,value",
    [
        ("date", "2026-02-31"),
        ("layout", ["section-chart"]),
        ("slug", "unrelated-note"),
        ("layout", "../../base"),
        ("related", {"label": "테스트", "url": "//other.example"}),
        ("sources", []),
    ],
)
def test_invalid_chart_metadata_is_rejected(field, value):
    note = next(d for d in documents() if d["kind"] == "note")
    note[field] = value
    with pytest.raises(ValueError):
        validate_content_json(json.dumps(note).encode())


def test_chart_rejects_out_of_range_gap():
    note = next(d for d in documents() if d["kind"] == "note")
    note["chart"]["rows"][0]["gap"] = 2.5
    with pytest.raises(ValueError):
        validate_content_json(json.dumps(note).encode())

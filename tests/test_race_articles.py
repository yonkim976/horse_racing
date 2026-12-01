import json
import re
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from horse_racing.article_publishing import load_article_files, publish_articles
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import RaceArticle
from horse_racing.web.app import create_app
from horse_racing.web.database import create_web_session_factory

_THIRD_PARTY_DATA = re.compile(
    r"검\s*빛|gumvit|인기도|(?<![가-힣])인기|전문지|전문위원|[0-9]+\s*점\b",
    re.I,
)


_SEED_DIR = Path("src/horse_racing/web/data/race_articles")


@pytest.fixture
def article_database(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'articles.sqlite3'}"
    engine = create_engine_for_url(database_url)
    RaceArticle.__table__.create(engine)
    writer = sessionmaker(bind=engine)
    reader = create_web_session_factory(database_url)
    return writer, reader


@pytest.fixture
def archive_client(article_database):
    writer, reader = article_database
    articles = load_article_files(sorted(_SEED_DIR.glob("*.json")))
    with writer.begin() as session:
        publish_articles(session, articles)
        publish_articles(session, articles)
    with reader() as session:
        stored = dict(session.execute(select(RaceArticle.slug, RaceArticle.content)).all())
        assert stored == articles
    with TestClient(create_app(session_factory=reader)) as client:
        yield client


def test_public_race_article_uses_database_content(archive_client):
    detail_path = "/articles/2026-11-27-busan-1r"
    client = archive_client
    for user_agent, layout in [("Mozilla/5.0", "desktop"), ("Mozilla/5.0 iPhone", "mobile")]:
        headers = {"user-agent": user_agent}
        listing = client.get("/articles", headers=headers)
        assert listing.status_code == 200
        assert "user-agent" in listing.headers["vary"].lower()
        index = BeautifulSoup(listing.text, "html.parser")
        assert index.html["data-layout"] == layout
        assert index.select_one('nav a[href="/articles"][aria-current="page"]')
        assert index.select_one(f'main a[href="{detail_path}"]')

        response = client.get(detail_path, headers=headers)
        assert response.status_code == 200
        assert not _THIRD_PARTY_DATA.search(response.text)
        detail = BeautifulSoup(response.text, "html.parser")
        assert detail.html["data-layout"] == layout
        assert detail.select_one('link[rel="canonical"]')["href"] == (
            "https://mapilog.xyz" + detail_path
        )
        assert len(detail.select("#summary li")) == 3
        assert len(detail.select("#pace dt")) == 3
        assert len(detail.select("#variables li")) == 3
        assert [node["id"] for node in detail.select(".race-article-runners details")] == [
            f"horse-{number}" for number in range(1, 12)
        ]
        assert len(detail.select(".race-article-runners details:not([open])")) == 11
        horse_links = detail.select("#picks [data-article-horse-link]")
        assert len(horse_links) == 4
        assert all(
            detail.select_one(link["href"] + " .race-article-facts") for link in horse_links
        )
    assert client.get("/articles/draft").status_code == 404
    assert "<loc>https://mapilog.xyz/articles</loc>" in client.get("/sitemap.xml").text
    sitemap = client.get("/sitemaps/articles.xml")
    assert f"<loc>https://mapilog.xyz{detail_path}</loc>" in sitemap.text


def test_article_archive_contains_every_race_and_excludes_third_party_data(archive_client):
    cities_by_day = {
        "2026-11-29": {"seoul": range(1, 12), "yeongcheon": range(1, 7)},
        "2026-11-28": {"seoul": range(1, 12), "jeju": range(1, 7)},
        "2026-11-27": {"busan": range(1, 11), "jeju": range(1, 8)},
        "2026-11-22": {"seoul": (1, 9, 10, 11), "yeongcheon": (5, 6)},
    }
    review = "/articles/2026-11-28-seoul-7-11r-review"
    expected = {review} | {
        f"/articles/{day}-{city}-{number}r"
        for day, cities in cities_by_day.items()
        for city, races in cities.items()
        for number in races
    }

    client = archive_client
    listing = client.get("/articles")
    assert listing.status_code == 200
    assert not _THIRD_PARTY_DATA.search(listing.text)
    index = BeautifulSoup(listing.text, "html.parser")
    archive = [link["href"] for link in index.select(".race-articles-card")]
    assert len(archive) == len(set(archive))
    assert expected <= set(archive)
    dates = [section["id"] for section in index.select(".race-articles-day")]
    assert dates == sorted(dates, reverse=True)

    sitemap = client.get("/sitemaps/articles.xml")
    sitemap_root = ElementTree.fromstring(sitemap.content)
    sitemap_urls = {element.text for element in sitemap_root.findall(".//{*}loc")}
    assert {f"https://mapilog.xyz{path}" for path in archive} <= sitemap_urls

    for path in archive:
        response = client.get(path)
        assert response.status_code == 200, path
        assert not _THIRD_PARTY_DATA.search(response.text), path
        detail = BeautifulSoup(response.text, "html.parser")
        assert detail.select_one("#summary li"), path
        if path == review:
            assert len(detail.select("section[id^=review-]")) == 5
        picks = detail.select("#picks [data-article-horse-link]")
        assert all(detail.select_one(link["href"] + " summary") for link in picks), path


def test_publish_and_replace_without_restarting_the_web_app(article_database, monkeypatch):
    writer, reader = article_database
    now = monotonic()
    monkeypatch.setattr("horse_racing.web.security.monotonic", lambda: now)
    slug = "2026-11-27-busan-1r"
    articles = load_article_files([_SEED_DIR / f"{slug}.json"])
    path = f"/articles/{slug}"

    with TestClient(create_app(session_factory=reader)) as client:
        assert client.get(path).status_code == 404
        assert path not in client.get("/articles").text
        with writer.begin() as session:
            publish_articles(session, articles)
        now += 21
        assert path in client.get("/articles").text
        assert articles[slug]["title"] in client.get(path).text
        assert path in client.get("/sitemaps/articles.xml").text

        revised = {slug: {**articles[slug], "title": "수정한 분석글 제목"}}
        with pytest.raises(ValueError, match="--replace"), writer.begin() as session:
            publish_articles(session, revised)
        assert articles[slug]["title"] in client.get(path).text

        with writer.begin() as session:
            publish_articles(session, revised, replace=True)
        now += 21
        assert revised[slug]["title"] in client.get(path).text
        assert revised[slug]["title"] in client.get("/articles").text


def test_reject_invalid_or_excluded_content_before_publishing(tmp_path):
    slug = "2026-11-27-busan-1r"
    original = load_article_files([_SEED_DIR / f"{slug}.json"])[slug]
    sample = tmp_path / "article.json"
    sample.write_text(json.dumps({**original, "description": "검빛 인기도 70점"}))
    with pytest.raises(ValueError, match="외부 명칭"):
        load_article_files([sample])
    sample.write_text(json.dumps({**original, "slug": "../analysis"}))
    with pytest.raises(ValueError, match="slug"):
        load_article_files([sample])

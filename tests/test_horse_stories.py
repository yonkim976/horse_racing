from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import seeded_session

from horse_racing.db.models import Horse
from horse_racing.web.app import create_app

PHONE_HEADERS = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
INDEX_PATH = "/stories"
STORY_PATH = "/stories/gangpungma"
HORSE_PATH = "/horses/0045769"
VIDEO_URL = "https://youtu.be/fvSlb1mKl8c"
STORY_TITLE = "강풍마, 바람은 뒤에서 불었다"


@pytest.fixture
def client():
    def unexpected_database_access():
        raise AssertionError("Horse stories must not open a database session")

    with TestClient(create_app(unexpected_database_access), base_url="https://mapilog.xyz") as api:
        yield api


@pytest.mark.parametrize(("headers", "layout"), [({}, "desktop"), (PHONE_HEADERS, "mobile")])
def test_story_index_and_detail_link_to_video_and_profile(client, headers, layout):
    index = client.get(INDEX_PATH, headers=headers)
    assert index.status_code == 200
    index_html = BeautifulSoup(index.text, "html.parser")
    assert index_html.html["data-layout"] == layout
    assert index_html.main.h1.get_text(strip=True) == "마필 이야기"
    assert index_html.main.find("a", href=STORY_PATH)

    detail = client.get(STORY_PATH, headers=headers)
    assert detail.status_code == 200
    detail_html = BeautifulSoup(detail.text, "html.parser")
    assert detail_html.html["data-layout"] == layout
    assert STORY_TITLE in detail_html.main.h1.get_text(" ", strip=True)
    assert detail_html.main.find("a", href=INDEX_PATH)
    assert detail_html.main.find("a", href=HORSE_PATH)
    video = detail_html.main.find("a", href=VIDEO_URL)
    assert video["target"] == "_blank"
    assert "noopener" in video["rel"]
    assert detail_html.find("iframe", src=lambda src: src and "youtube" in src) is None


def test_gangpungma_chapters_link_to_video_timestamps_and_race_sources(client):
    response = client.get(STORY_PATH)
    assert response.status_code == 200
    main = BeautifulSoup(response.text, "html.parser").main
    chapters = main.select('nav[aria-labelledby="chapter-title"] a')
    expected = [
        (0, "00:00"), (22, "00:22"), (58, "00:58"),
        (88, "01:28"), (137, "02:17"), (190, "03:10"),
        (234, "03:54"), (290, "04:50"), (362, "06:02"),
    ]
    assert [(link["href"], link.span.get_text(strip=True)) for link in chapters] == [
        (f"{VIDEO_URL}?t={seconds}", timestamp) for seconds, timestamp in expected
    ]
    assert all(link["target"] == "_blank" and "noopener" in link["rel"] for link in chapters)
    assert main.find("a", href="/articles/2026-12-06-seoul-9r")
    assert main.find("a", href="/races/55612?view=full")
    footer = main.select_one(".story-text footer")
    assert "글 마필로그" in " ".join(footer.get_text(" ", strip=True).split())
    assert footer.find("a", href="#milestones")
    source_video = footer.find("a", href=VIDEO_URL)
    assert source_video["target"] == "_blank" and "noopener" in source_video["rel"]


@pytest.mark.parametrize("path", [INDEX_PATH, STORY_PATH])
def test_story_metadata_and_layout_preferences(client, path):
    for query, robots in (
        ("", "index,follow"),
        ("?utm_source=example", "index,follow"),
        ("?unknown=value", "noindex,follow"),
    ):
        response = client.get(path + query)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        assert {"cookie", "user-agent"} <= {
            token.strip().lower() for token in response.headers["vary"].split(",")
        }
        soup = BeautifulSoup(response.text, "html.parser")
        assert soup.find("link", rel="canonical")["href"] == f"https://mapilog.xyz{path}"
        assert soup.find("meta", attrs={"name": "robots"})["content"] == robots
        assert soup.find("meta", attrs={"name": "description"})["content"]

    forced = client.get(path + "?layout=mobile")
    assert forced.status_code == 200
    assert "hr-layout=mobile" in forced.headers["set-cookie"]
    assert 'data-layout="mobile"' in forced.text
    assert 'data-layout="mobile"' in client.get(path).text

    automatic = client.get(path + "?layout=auto")
    assert automatic.status_code == 200
    assert 'data-layout="desktop"' in automatic.text
    assert 'data-layout="desktop"' in client.get(path).text
    assert client.get(path + "?layout=tablet").status_code == 422
    assert client.get(path + "?layout=desktop&layout=mobile").status_code == 422


def test_missing_story_has_friendly_404_and_recovers_to_index(client):
    response = client.get("/stories/unpublished", headers=PHONE_HEADERS)
    assert response.status_code == 404
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-robots-tag"] == "noindex"
    soup = BeautifulSoup(response.text, "html.parser")
    assert soup.html["data-layout"] == "mobile"
    assert "마필 이야기" in soup.main.h1.get_text(strip=True)
    assert soup.main.find("a", href=INDEX_PATH)
    assert soup.find("link", rel="canonical") is None


def test_primary_sitemap_includes_the_public_story_urls(client):
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [
        item.text
        for item in ElementTree.fromstring(response.content).findall("s:url/s:loc", namespace)
    ]
    assert "https://mapilog.xyz" + INDEX_PATH in urls
    assert "https://mapilog.xyz" + STORY_PATH in urls


def test_home_and_matching_horse_profile_link_to_featured_story(tmp_path):
    factory = seeded_session(tmp_path)
    with factory() as session:
        session.add_all([
            Horse(kra_horse_id="0045769", name_ko="강풍마", meet_code=1),
            Horse(kra_horse_id="0045770", name_ko="강풍마", meet_code=1),
        ])
        session.commit()

    with TestClient(create_app(factory), base_url="https://mapilog.xyz") as api:
        for headers in ({}, PHONE_HEADERS):
            for path in ("/", HORSE_PATH):
                response = api.get(path, headers=headers)
                assert response.status_code == 200
                soup = BeautifulSoup(response.text, "html.parser")
                assert soup.main.find("a", href=STORY_PATH)

        other_horse = api.get("/horses/0045770")
        assert other_horse.status_code == 200
        assert BeautifulSoup(other_horse.text, "html.parser").find("a", href=STORY_PATH) is None

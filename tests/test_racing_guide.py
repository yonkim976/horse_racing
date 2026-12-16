import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from horse_racing.web.app import create_app
from horse_racing.web.home_media import RACING_GUIDES
from horse_racing.web.racing_data import load_data_stories

PHONE_HEADERS = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}


@pytest.fixture
def client():
    def unexpected_database_access():
        raise AssertionError("Racing guide pages must not open a database session")

    app = create_app(unexpected_database_access)
    with TestClient(app, base_url="https://mapilog.xyz") as client:
        yield client


@pytest.mark.parametrize(
    ("headers", "layout"), [({}, "desktop"), (PHONE_HEADERS, "mobile")],
)
def test_guide_index_and_lessons_use_shared_shell_and_link_to_each_other(client, headers, layout):
    index = client.get("/racing-guide", headers=headers)
    assert index.status_code == 200

    soup = BeautifulSoup(index.text, "html.parser")
    assert soup.html["data-layout"] == layout
    content = soup.select_one("main#mag-main")
    assert content.h1.get_text(strip=True) == "경마 길라잡이"
    assert soup.select_one('.mag-nav a[aria-current="page"]')["href"] == "/racing-guide"
    assert soup.select_one('meta[property="og:image"]')["content"].endswith("/home/hero.webp")
    lesson_links = content.select('a[href^="/racing-guide/"]')
    lesson_paths = list(dict.fromkeys(link["href"] for link in lesson_links))
    assert lesson_paths == [f"/racing-guide/{number}" for number in range(1, 6)]

    slug = next(iter(load_data_stories()))
    assert content.find("a", href=f"/racing-data/{slug}")
    for guide in RACING_GUIDES:
        path = f"/racing-guide/{guide.number}"
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        detail = BeautifulSoup(response.text, "html.parser")
        assert detail.html["data-layout"] == layout
        lesson = detail.select_one("main#mag-main")
        assert guide.title in lesson.h1.get_text(strip=True)
        assert lesson.find("a", href="/racing-guide")
        assert lesson.article.select_one("table caption")
        assert lesson.article.select_one("details summary")
        footer = lesson.article.find("footer")
        assert "글 마필로그" in " ".join(footer.get_text(" ", strip=True).split())
        if guide.number == 1:
            assert "2026년 12월 8일 집계" in footer.get_text(" ", strip=True)
            assert footer.find("a", href="/horses")
        else:
            assert "2022년 6월 24일" in footer.get_text(" ", strip=True)
            assert footer.find("a", href="/races/26962")
            assert footer.find("a", href="/schedule?date=2022-06-24&meet=3")
        assert detail.select_one('.mag-nav a[aria-current="location"]')["href"] == "/racing-guide"
        assert lesson.select_one('nav a[aria-current="page"]')["href"] == path
        image = detail.select_one('meta[property="og:image"]')["content"]
        expected = f"guide-{guide.number}.jpg" if guide.number >= 3 else "hero.webp"
        assert image == f"https://mapilog.xyz/static/images/home/{expected}"
        assert detail.select_one('meta[name="twitter:image"]')["content"] == image
        assert detail.select_one('meta[name="twitter:card"]')["content"] == "summary_large_image"
        video = lesson.article.select_one('a[href^="https://youtu.be/"]')
        if guide.video_id:
            assert video["href"] == f"https://youtu.be/{guide.video_id}"
            assert video["target"] == "_blank" and "noopener" in video["rel"]
        else:
            assert video is None
        assert not detail.find("iframe")
        next_path = f"/racing-guide/{guide.number + 1}" if guide.number < 5 else "/racing-data"
        assert lesson.article.find("a", href=next_path)

    site_help = client.get("/guide", headers=headers)
    assert site_help.status_code == 200
    assert BeautifulSoup(site_help.text, "html.parser").h1.get_text(strip=True) == "이용 안내"


@pytest.mark.parametrize("path", ["/racing-guide", "/racing-guide/3"])
def test_guide_canonical_tracking_and_layout_preferences(client, path):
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


@pytest.mark.parametrize("number", ["0", "6", "03", "unpublished"])
def test_missing_guide_lesson_has_friendly_404(client, number):
    response = client.get(f"/racing-guide/{number}")
    assert response.status_code == 404
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-robots-tag"] == "noindex"
    soup = BeautifulSoup(response.text, "html.parser")
    main = soup.select_one("main#mag-main")
    assert "경마 길라잡이" in main.h1.get_text(strip=True)
    assert main.find("a", href="/racing-guide")
    assert soup.find("link", rel="canonical") is None

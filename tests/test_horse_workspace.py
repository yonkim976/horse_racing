from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from horse_racing.db.base import Base
from horse_racing.db.models import Horse
from horse_racing.web.app import create_app
from horse_racing.web.horse_directory import load_horse_directory_summary


@pytest.fixture
def directory_client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    profiles = [
        ("101", "서울별", 1, "국6", "한국", True),
        ("102", "서울외국", 1, "외4", "미국", True),
        ("103", "서울은퇴별", 1, "국6", "한국", False),
        ("301", "부산별", 3, "국5", "한국", True),
        ("302", "부산외국", 3, "외4", "호주", True),
        ("201", "제주별", 2, "제6", "한국", True),
        ("202", "제주신마", 2, "미", "한국", True),
    ]
    with factory.begin() as session:
        for official_id, name, meet, grade, origin, active in profiles:
            session.add(
                Horse(
                    kra_horse_id=official_id,
                    name_ko=name,
                    meet_code=meet,
                    grade=grade,
                    origin_country=origin,
                    is_active=active,
                    active_status_observed_at_ms=1,
                    active_status_source="test",
                )
            )
    with TestClient(create_app(session_factory=factory)) as client:
        yield client, factory
    engine.dispose()


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return BeautifulSoup(response.text, "html.parser")


def test_overview_has_search_and_summary_without_horse_list(directory_client):
    client, factory = directory_client
    soup = page(client, "/horses")
    assert soup.select_one('form[role="search"] input[name="q"]')
    assert soup.select_one("table.grade-grid")
    assert not soup.select_one(".horses")
    with factory() as session:
        summary = load_horse_directory_summary(session, None, "rating")
    expected = {
        cell["href"]
        for row in summary["rows"]
        for cell in row["cells"]
        if cell["href"] and cell["count"]
    }
    expected.update(cell["href"] for cell in summary["totals"] if cell["href"] and cell["count"])
    actual = {a["href"] for a in soup.select('table.grade-grid a[href^="/horses/list?"]')}
    assert expected == actual
    assert any(node.get_text(strip=True) == "0" for node in soup.select("table.grade-grid td span"))


@pytest.mark.parametrize(
    ("meet", "columns"),
    [(1, ["국산마", "외산마", "합계"]), (3, ["국산마", "외산마", "합계"]), (2, ["두수"])],
)
def test_regional_summary_links_match_filtered_lists(directory_client, meet, columns):
    client, factory = directory_client
    soup = page(client, f"/horses?meet={meet}")
    table = soup.select_one("table.grade-grid")
    assert table
    headings = [th.get_text(" ", strip=True) for th in table.select("thead th")]
    assert headings[1:] == columns
    assert not soup.select_one(".horses")
    with factory() as session:
        summary = load_horse_directory_summary(session, meet, "rating")
    expected = {
        cell["href"]: cell["count"]
        for cells in [*(row["cells"] for row in summary["rows"]), summary["totals"]]
        for cell in cells
        if cell["href"] and cell["count"]
    }
    assert len(table.select("tbody td, tfoot td")) == (len(summary["rows"]) + 1) * len(columns)
    links = table.select('a[href^="/horses/list?"]')
    actual = {link["href"]: int(link.get_text(strip=True).replace(",", "")) for link in links}
    assert actual == expected
    for href, count in actual.items():
        assert urlsplit(href).path == "/horses/list"
        listing = page(client, href)
        assert len(listing.select(".horses a.name")) == count


def test_list_and_search_include_expected_horses_and_filters(directory_client):
    client, _ = directory_client
    listing = page(client, "/horses/list")
    assert len(listing.select(".horses a.name")) == 6
    assert listing.select_one('select[name="meet"]')
    assert listing.select_one('select[name="grade"]')
    assert listing.select_one('select[name="origin"]')
    assert not listing.select_one('select[name="status"]')
    for path in ("/horses/list?q=별", "/horses?q=별"):
        result = page(client, path)
        names = {a.get_text(" ", strip=True).split()[0] for a in result.select(".horses a.name")}
        assert names == {"서울별", "서울은퇴별", "부산별", "제주별"}
        assert result.select_one('select[name="status"]')


def test_search_uses_only_horse_names(directory_client):
    client, _ = directory_client
    overview = page(client, "/horses")
    assert "마번" not in overview.get_text()
    assert overview.select_one("#q")["placeholder"] == "마명으로 검색…"
    for path in ("/horses?q=101", "/horses/list?q=10", "/horses/list?q=%25"):
        result = page(client, path)
        assert not result.select(".horses a.name")
        assert "마번" not in result.select_one(".blank").get_text()
    by_name = page(client, "/horses/list?q=서울별")
    assert by_name.select_one(".horses a.name")["href"] == "/horses/101"
    assert "통산 전적" in by_name.select_one(".horses .career").get_text()


def test_horse_number_only_in_profile_facts(directory_client):
    client, _ = directory_client
    for path in ("/horses/list", "/horses/list?q=서울"):
        results = page(client, path)
        assert "마번" not in results.get_text()
        assert results.select_one('a.name[href="/horses/101"]').get_text(strip=True) == "서울별"
    profile = page(client, "/horses/101")
    assert "101" not in profile.select_one(".dossier").get_text()
    facts = profile.select_one("#profile .facts")
    assert facts.find_previous_sibling("h2").get_text(strip=True) == "기본정보"
    assert facts.find("dt", string="마번").find_next_sibling("dd").text == "101"
    assert profile.get_text().count("마번") == 1


def test_profile_links_to_preserved_horse_history(directory_client):
    client, _ = directory_client
    profile = page(client, "/horses/101")
    link = profile.select_one('a[href="/horses/101?tab=history"]')
    assert link
    history = client.get(link["href"])
    assert history.status_code == 200
    assert "이력" in BeautifulSoup(history.text, "html.parser").get_text(" ", strip=True)


@pytest.mark.parametrize("layout", ["desktop", "mobile"])
def test_racing_menu_links_and_horse_tabs(directory_client, layout):
    client, _ = directory_client
    expected = [
        "/horses", "/jockeys", "/trainers", "/owners",
        *(f"/racecourses/{course}/course" for course in ("seoul", "busan", "jeju", "yeongcheon")),
    ]
    for path in ["/horses", "/horses/list", "/horses/101?tab=history"]:
        join = "&" if "?" in path else "?"
        doc = page(client, f"{path}{join}layout={layout}")
        assert doc.html["data-layout"] == layout
        assert doc.select_one('link[href*="directory-responsive.css"]')
        assert doc.select_one('script[src*="racing-info.js"][defer]')
        menu = doc.select_one(f".mag-racing-info--{layout}[data-current]")
        assert [a["href"] for a in menu.select("a")] == expected
        assert menu.select_one("a[aria-current]")["href"] == "/horses"
        assert doc.select_one('.mag-nav > a[href="/racing-guide"]')
    assert doc.select_one('script[src*="horse-history.js"][defer]')
    assert doc.select_one("#horse-history")
    assert doc.select_one('#directory-tabs [aria-current="page"]').text == "말 이력"
    assert "마번" not in doc.get_text()


def test_search_refinements_do_not_restore_number_search(directory_client):
    client, _ = directory_client
    result = page(client, "/horses/list?q=별&meet=0&status=retired&sort=name")
    assert [a["href"] for a in result.select(".horses a.name")] == ["/horses/103"]
    result = page(client, "/horses/list?q=별&meet=1&status=active&grade=6")
    assert [a["href"] for a in result.select(".horses a.name")] == ["/horses/101"]

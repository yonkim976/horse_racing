from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.web.app import create_app


def test_full_race_detail_tables_pin_identity_and_link_course_records(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path)), headers=PHONE_HEADERS) as client:
        response = client.get("/races/1?view=full&tab=course")

    assert response.status_code == 200
    page = BeautifulSoup(response.text, "html.parser")
    result_tables = page.select("#race-result .race-v2-identity-table")
    section_tables = page.select("#race-sections .race-v2-identity-table")
    assert len(result_tables) == 1
    assert len(section_tables) == 2
    for table in result_tables + section_tables:
        assert table.parent["tabindex"] == "0"
        assert table.select_one("thead .race-v2-horse").get_text(strip=True) == "마번 / 마명"
        identity = table.select_one("tbody .race-v2-horse")
        assert identity.select_one(".silk-number").get_text(strip=True) == "1"
        assert identity.select_one("a.entity-link").get_text(strip=True) == "바람의별"
        excluded = table.select_one("tbody tr:has(.silk-7) .race-v2-rank")
        assert excluded.select_one(".race-finish-code").get_text(strip=True) == "94"
        assert excluded.select_one(".race-finish-ruling").get_text(strip=True) == "출전제외"

    map_description = page.select_one("#racecourse-map svg desc").get_text(strip=True)
    assert "선택하면" not in map_description
    records = urlsplit(page.select_one("#racecourse-map .race-v2-section-link")["href"])
    assert parse_qs(records.query) == {"view": ["full"], "tab": ["sections"]}
    assert records.fragment == "race-sections"
    assert page.select_one("#race-section-tables")


def test_race_result_pairs_horses_with_jockeys_and_marks_numeric_columns(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        desktop = client.get("/races/1")
        mobile = client.get("/races/1?view=full", headers=PHONE_HEADERS)
        for response in (desktop, mobile):
            result = BeautifulSoup(response.text, "html.parser").select_one("#race-result")
            podium = result.select(".race-v2-standings li")
            assert len(podium) == 1
            assert podium[0].select_one('a[href^="/horses/"]').get_text(strip=True) == "바람의별"
            jockey = podium[0].select_one('a[href="/jockeys/080101"]')
            assert jockey.get_text(strip=True) == "한기수"

            headers = result.select(".entry-table thead th")
            cells = result.select(".entry-table tbody tr:first-child td")
            for header, cell in zip(headers, cells, strict=True):
                numeric = "numeric" in cell.get("class", [])
                assert ("entry-number" in header.get("class", [])) == numeric


def test_race_toolbar_is_shared_by_phone_tablet_and_desktop(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        desktop = client.get("/races/1")
        mobile = client.get("/races/1?view=full", headers=PHONE_HEADERS)
        tablet = client.get("/races/1?tab=sections", headers={"user-agent": "Mozilla/5.0 (iPad)"})
        trial = client.get("/running-trials/1")
    assert "race-sheet.css" not in trial.text
    for response in (desktop, mobile, tablet):
        doc = BeautifulSoup(response.text, "html.parser")
        sheet = doc.select_one('link[href*="race-sheet.css"]')
        assert sheet and not sheet.has_attr("media")
        actions = doc.select_one(".race-v2-actions")
        assert actions.select_one('a[href^="/analysis?"]').get_text(strip=True) == "경주 예측"
        assert actions.select_one("[data-race-video]")["target"] == "_blank"
        assert doc.select_one(".passing-controls [data-passing-checkpoints]")
        assert doc.select_one(".passing-controls [data-passing-next]")
    assert "경주 요약" in mobile.text

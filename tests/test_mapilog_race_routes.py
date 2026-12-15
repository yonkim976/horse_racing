from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.web.app import create_app


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_missing_race_detail_has_schedule_return(tmp_path: Path, headers: dict) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/races/99999", headers=headers)

    assert response.status_code == 404
    soup = BeautifulSoup(response.text, "html.parser")
    assert any(urlsplit(link.get("href", "")).path == "/schedule" for link in soup.find_all("a"))


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_analysis_rejects_missing_race(
    tmp_path: Path,
    headers: dict,
) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        missing = client.get("/analysis?race_id=99999", headers=headers)

    assert missing.status_code == 404
    assert "제주 1R" not in missing.text


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_analysis_without_race_id_is_available(tmp_path: Path, headers: dict) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/analysis", headers=headers)
    assert response.status_code == 200


def test_mobile_race_summary_links_to_full_result(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        summary = client.get("/races/1", headers=PHONE_HEADERS)

    assert summary.status_code == 200
    assert "경주 목록" in summary.text
    assert "바람의별" in summary.text
    soup = BeautifulSoup(summary.text, "html.parser")
    back = urlsplit(soup.select_one(".ma-back")["href"])
    assert back.path == "/schedule"
    assert parse_qs(back.query) == {"date": ["2026-08-21"], "meet": ["2"], "race_id": ["1"]}
    links = [urlsplit(a.get("href", "")) for a in soup.find_all("a")]
    assert any(
        link.path == "/races/1" and parse_qs(link.query).get("view") == ["full"] for link in links
    )


def test_mobile_full_race_shows_result_tab(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        full = client.get("/races/1?view=full", headers=PHONE_HEADERS)

    assert full.status_code == 200
    full_page = BeautifulSoup(full.text, "html.parser")
    result = full_page.select_one('[data-race-detail-pane="result"]')
    assert result is not None and not result.has_attr("hidden")
    assert "바람의별" in result.get_text()


def test_mobile_schedule_links_to_trials_on_selected_date(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/schedule?date=2026-08-13", headers=PHONE_HEADERS)

    assert response.status_code == 200
    soup = BeautifulSoup(response.text, "html.parser")
    assert any(
        urlsplit(link.get("href", "")).path == "/running-trials/1" for link in soup.find_all("a")
    )


def test_mobile_summary_and_detail_tabs_have_distinct_cache_entries(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path)), headers=PHONE_HEADERS) as client:
        for suffix, tab in [
            ("", None),
            ("?view=full", "result"),
            ("?tab=sections", "sections"),
            ("?tab=dividends", "dividends"),
            ("?view=full", "result"),
            ("", None),
        ]:
            response = client.get("/races/1" + suffix)
            assert response.status_code == 200
            doc = BeautifulSoup(response.text, "html.parser")
            active = doc.select_one('[data-race-detail-tab][aria-current="page"]')
            if tab:
                assert active and active["data-race-detail-tab"] == tab
                assert doc.select_one(f'[data-race-detail-pane="{tab}"]:not([hidden])')
            else:
                assert active is None and doc.select_one('a[href="/races/1?view=full"]')


@pytest.mark.parametrize(
    "query", ["race_id=1&date=2026-08-13", "race_id=1&meet=1", "race_id=99999"]
)
def test_explicit_race_filter_conflict_is_not_replaced_or_exported(
    tmp_path: Path, query: str
) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        for path in ("/analysis", "/api/analysis/export.csv"):
            response = client.get(f"{path}?{query}")
            assert response.status_code == 404
            assert "바람의별" not in response.text

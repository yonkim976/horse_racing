"""The desktop workspace fragment keeps normal page and mobile responses intact."""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import seeded_session

from horse_racing.web.app import create_app

FRAGMENT = {"X-Analysis-Fragment": "workspace"}


@pytest.mark.parametrize("tab", ["forecast", "field", "records", "overview", "pace", "memo"])
def test_workspace_fragment_has_only_requested_content_and_inert_data(tmp_path: Path, tab: str):
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get(f"/analysis?race_id=1&tab={tab}", headers=FRAGMENT)
    assert response.status_code == 200
    assert response.headers["X-Analysis-Fragment"] == "workspace"
    assert "x-analysis-fragment" in response.headers["Vary"].lower()
    document = BeautifulSoup(response.text, "html.parser")
    assert document.html is None
    assert document.select_one(".site-header") is None
    workspace = document.select_one("[data-race-workspace]")
    assert workspace["data-analysis-tab-current"] == tab
    assert workspace.select_one(".ra-date-form") is not None
    assert workspace.select_one(".ra-rounds") is not None
    assert (
        workspace.select_one('[data-analysis-tab][aria-current="page"]')["data-analysis-tab"] == tab
    )
    panes = workspace.select("[data-analysis-pane]")
    assert [p["data-analysis-pane"] for p in panes if not p.has_attr("hidden")] == [tab]
    assert all(not p.get_text(strip=True) for p in panes if p.has_attr("hidden"))
    payload = json.loads(document.select_one("#race-study-data").string)
    assert payload["race"]["id"] == 1
    assert payload["runners"]
    assert all(
        s.get("type") == "application/json" and not s.has_attr("src")
        for s in document.select("script")
    )


@pytest.mark.parametrize("fragment_first", [True, False])
def test_fragment_and_full_document_do_not_share_response_cache(
    tmp_path: Path, fragment_first: bool
):
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        for fragment in [fragment_first, not fragment_first, fragment_first]:
            response = client.get(
                "/analysis?race_id=1&tab=field", headers=FRAGMENT if fragment else {}
            )
            assert response.status_code == 200
            document = BeautifulSoup(response.text, "html.parser")
            assert (document.select_one(".site-header") is None) == fragment
            assert (response.headers.get("X-Analysis-Fragment") == "workspace") == fragment
            assert "x-analysis-fragment" in response.headers["Vary"].lower()
            assert (
                document.select_one('[data-analysis-tab="field"][aria-current="page"]') is not None
            )


def test_mobile_ignores_desktop_fragment_header(tmp_path: Path):
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/analysis?race_id=1&layout=mobile", headers=FRAGMENT)
    assert response.status_code == 200
    document = BeautifulSoup(response.text, "html.parser")
    assert document.html is not None
    assert document.select_one(".ma-page") is not None
    assert "X-Analysis-Fragment" not in response.headers
    assert "analysis-navigation.js" not in response.text


def test_fragment_without_race_still_has_working_date_and_venue_controls(tmp_path: Path):
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/analysis?date=2026-08-21&meet=1&tab=field", headers=FRAGMENT)
    assert response.status_code == 200
    document = BeautifulSoup(response.text, "html.parser")
    assert document.select_one("[data-race-workspace]")["data-race-id"] == ""
    assert document.select_one("[data-calendar-value]")["value"] == "2026-08-21"
    assert document.select_one('.ra-date-form input[name="meet"]')["value"] == "1"
    assert document.select_one(".ra-empty") is not None


def test_fragment_does_not_bypass_query_validation():
    def unavailable_session():
        raise AssertionError("invalid fragments must not access the database")

    with TestClient(create_app(session_factory=unavailable_session)) as client:
        response = client.get("/analysis?history_limit=1000", headers=FRAGMENT)
    assert response.status_code == 422


@pytest.mark.parametrize("layout", ["desktop", "mobile"])
def test_prediction_opens_same_runner_in_comparison_and_records(tmp_path: Path, layout: str):
    from urllib.parse import parse_qs, urlsplit

    with TestClient(create_app(seeded_session(tmp_path))) as client:
        url = f"/analysis?layout={layout}&race_id=1&entry=1&sort_prob=win&history_limit=60"
        response = client.get(url)
        assert response.status_code == 200
        page = BeautifulSoup(response.text, "html.parser")
        assert page.html["data-layout"] == layout
        assert len(page.select("[data-analysis-tab]")) == 6
        assert page.select_one('[data-ap-entry="1"][data-ap-current]')
        assert page.select_one('[data-ap-sort-header="win"][aria-sort="descending"]')
        for selector in ['[data-ap-inline="1"]', '[data-ap-profile="1"]']:
            links = page.select(f"{selector} [data-analysis-action]")
            assert len(links) == 2
            for link, tab in zip(links, ("field", "records"), strict=True):
                dest = urlsplit(link["href"])
                params = parse_qs(dest.query)
                assert dest.path == "/analysis"
                assert params["tab"] == [tab]
                assert params["race_id"] == params["entry"] == ["1"]
                assert params["history_limit"] == ["60"]
                assert ("add_compare" in params) == (tab == "field")

        for tab in ("field", "records", "overview", "pace", "memo"):
            response = client.get(url + f"&tab={tab}")
            assert response.status_code == 200
            pane = BeautifulSoup(response.text, "html.parser")
            visible = pane.select_one('[data-analysis-pane]:not([hidden])')
            assert visible["data-analysis-pane"] == tab
            assert pane.select_one("[data-analysis-prediction]") is None
            assert pane.select_one(f'[data-analysis-tab="{tab}"][aria-current="page"]')


def test_analysis_selection_is_not_reused_across_requests(tmp_path: Path):
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        for sort in ("win", "place", "win"):
            response = client.get(f"/analysis?race_id=1&sort_prob={sort}", headers=FRAGMENT)
            assert response.status_code == 200
            page = BeautifulSoup(response.text, "html.parser")
            assert page.select_one("[data-analysis-prediction]")["data-ap-sort"] == sort
        for query in ("entry=0", "entry=1&entry=2", "sort_prob=bad", "add_compare=bad"):
            assert client.get("/analysis?race_id=1&" + query).status_code == 422

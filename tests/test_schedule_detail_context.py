"""Schedule, race and trial pages must agree on the selected event and official result."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.db.models import Race, RunningTrialResult
from horse_racing.web.app import create_app


def test_all_venues_roundtrip_and_detail_cache(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path)), headers=PHONE_HEADERS) as client:
        for path, selector, id_key in (
            ("/races/1", ".ma-back", "race_id"),
            ("/races/1?view=full", ".race-v2-back", "race_id"),
            ("/running-trials/1", ".race-v2-back", "trial_id"),
        ):
            for all_venues in (True, False, True):
                response = (
                    client.get(path)
                    if not all_venues
                    else client.get(path + ("&" if "?" in path else "?") + "from_meet=all")
                )
                assert response.status_code == 200
                page = BeautifulSoup(response.text, "html.parser")
                back = urlsplit(page.select_one(selector)["href"])
                params = parse_qs(back.query)
                assert back.path == "/schedule" and params[id_key] == ["1"]
                assert params.get("meet") == (None if all_venues else ["2"])
                if path == "/races/1" and all_venues:
                    assert "from_meet=all" in page.select_one(".race-v2-primary")["href"]
        assert client.get("/races/1?from_meet=invalid").status_code == 422
        assert client.get("/running-trials/1?from_meet=all&from_meet=all").status_code == 422


def test_keep_trial_source_code_and_count_exclusion(tmp_path: Path) -> None:
    factory = seeded_session(tmp_path)
    with factory() as session:
        row = session.get(RunningTrialResult, 1)
        row.finish_position, row.finish_rank_raw = None, "94"
        row.judgement, row.margin_text = "출", "심사제외"
        session.commit()
    with TestClient(create_app(factory)) as client:
        page = BeautifulSoup(client.get("/running-trials/1").text, "html.parser")
        assert page.select_one(".trial-result-table .placing").get_text(strip=True) == "94"
        assert "마사회 코드" in page.select_one(".trial-code-note").get_text()
        assert "심사제외 1두" in page.select_one("#trial-result .panel-heading").get_text()
        for headers in ({}, PHONE_HEADERS):
            listing = client.get("/schedule?date=2026-08-13", headers=headers)
            assert "심사제외 1" in BeautifulSoup(listing.text, "html.parser").get_text().replace(
                "\xa0", " "
            )


def test_cancelled_race_has_no_result_or_prediction(tmp_path: Path) -> None:
    factory = seeded_session(tmp_path)
    with factory() as session:
        session.get(Race, 1).status = "cancelled"
        session.commit()
    with TestClient(create_app(factory)) as client:
        full = BeautifulSoup(client.get("/races/1?view=full").text, "html.parser")
        assert "경주 취소" in full.select_one("#race-detail-tab-result").get_text()
        assert not full.select("#race-result table, .race-v2-primary, .race-v2-standings")
        assert "출전 " not in full.select_one(".race-v2-facts").get_text()
        assert "경주 요약" not in full.get_text()
        mobile = BeautifulSoup(client.get("/races/1", headers=PHONE_HEADERS).text, "html.parser")
        assert "경주 취소" in mobile.select_one(".ma-title").get_text()
        assert not mobile.select("[data-runner-card], .ma-race-summary")


def test_pending_result_label_and_scratched_probability(tmp_path: Path, monkeypatch) -> None:
    factory = seeded_session(tmp_path)
    with factory() as session:
        race = session.get(Race, 1)
        race.status = "scheduled"
        now = race.scheduled_at_ms + 60000
        scratched = next(entry for entry in race.entries if entry.scratched)
        session.commit()
    monkeypatch.setattr("horse_racing.web.dashboard.now_seoul_ms", lambda: now)
    monkeypatch.setattr(
        "horse_racing.web.race_analysis.latest_win_probabilities", lambda *_: {scratched.id: 0.52}
    )
    with TestClient(create_app(factory)) as client:
        full = BeautifulSoup(client.get("/races/1").text, "html.parser")
        assert "결과 대기" in full.select_one(".race-v2-event-line").get_text()
        mobile = BeautifulSoup(client.get("/races/1", headers=PHONE_HEADERS).text, "html.parser")
        assert "결과 대기" in mobile.select_one(".ma-title").get_text()
        card = mobile.select_one(".ma-horse-row.is-scratched").get_text()
        assert "94" in card and "출전제외" in card
        assert "%" not in card and "예측없음" not in card

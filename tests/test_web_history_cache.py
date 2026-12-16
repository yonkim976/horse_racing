"""Freshness and capacity of the analysis data cache through public routes."""

import importlib
from contextlib import nullcontext
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from test_dashboard import seeded_session

from horse_racing.db.models import Horse, Race
from horse_racing.web import request_policy
from horse_racing.web.race_analysis import AnalysisRace, RaceAnalysisPage

TODAY = date(2026, 8, 25)
OLD_DAY = date(2026, 8, 21)
CSV = "/api/analysis/export.csv"


@pytest.fixture
def analysis_cache(monkeypatch):
    app_module = importlib.import_module("horse_racing.web.app")
    security = importlib.import_module("horse_racing.web.security")
    analysis_module = importlib.import_module("horse_racing.web.race_analysis")
    clock = [1000.0]
    monkeypatch.setattr(app_module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(security, "monotonic", lambda: clock[0])
    monkeypatch.setattr(app_module, "today_seoul", lambda: TODAY)
    monkeypatch.setattr(analysis_module, "today_seoul", lambda: TODAY)
    monkeypatch.setattr(app_module.random, "random", lambda: 1.0)
    monkeypatch.delenv("MAPILOG_HISTORICAL_ANALYSIS_DATA_TTL_SECONDS", raising=False)

    loads = []
    load_page = app_module.load_race_analysis_page

    def track_load(session, **params):
        page = load_page(session, **params)
        loads.append((params, page))
        return page

    monkeypatch.setattr(app_module, "load_race_analysis_page", track_load)
    return app_module, clock, loads


def test_historical_html_expires_with_the_shared_data_after_a_correction(tmp_path, analysis_cache):
    app_module, clock, loads = analysis_cache
    factory = seeded_session(tmp_path)
    selection = f"date={OLD_DAY}&race_id=1"
    html = f"/analysis?{selection}&tab=field"
    with TestClient(app_module.create_app(factory)) as client:
        assert client.get(f"{CSV}?{selection}").status_code == 200
        with factory() as session:
            session.get(Horse, 1).name_ko = "정정된마명"
            session.commit()

        clock[0] += 298
        original = client.get(html)
        assert original.status_code == 200
        assert original.headers["x-mapilog-cache"] == "MISS"
        assert original.headers["cache-control"] == "private, max-age=2"
        assert "바람의별" in original.text
        assert "정정된마명" not in original.text
        assert len(loads) == 1
        clock[0] += 1
        hit = client.get(html)
        assert hit.headers["x-mapilog-cache"] == "HIT"
        assert hit.headers["cache-control"] == "private, max-age=1"

        clock[0] += 1
        corrected = client.get(html)
        assert corrected.headers["x-mapilog-cache"] == "MISS"
        assert "정정된마명" in corrected.text
        assert len(loads) == 2


@pytest.mark.parametrize(("day", "status", "selection"), [
    (TODAY, "completed", "?race_id=1"),
    (TODAY - timedelta(days=1), "completed", "?race_id=1"),
    (TODAY + timedelta(days=1), "scheduled", "?race_id=1"),
    (OLD_DAY, "scheduled", "?race_id=1"),
    (OLD_DAY, "completed", ""),
])
def test_recent_unfinished_and_auto_selected_analysis_keep_twenty_seconds(
    tmp_path, analysis_cache, day, status, selection,
):
    app_module, clock, loads = analysis_cache
    factory = seeded_session(tmp_path)
    with factory() as session:
        race = session.get(Race, 1)
        race.status = status
        race.race_date_local = day
        session.commit()

    with TestClient(app_module.create_app(factory)) as client:
        assert client.get(f"{CSV}{selection}").status_code == 200
        assert loads[0][1].selected_race.id == 1
        assert loads[0][1].selected_race.date == day.isoformat()
        clock[0] += 19
        assert client.get(f"{CSV}{selection}").status_code == 200
        assert len(loads) == 1
        clock[0] += 1
        assert client.get(f"{CSV}{selection}").status_code == 200
        assert len(loads) == 2


def test_analysis_data_key_reuses_equivalent_filters(tmp_path, analysis_cache, monkeypatch):
    app_module, _, loads = analysis_cache
    monkeypatch.setitem(request_policy._QUOTAS, "csv", (10, 10))
    with TestClient(app_module.create_app(seeded_session(tmp_path))) as client:
        for params in (
            "race_id=1&history_limit=1&horse=1&horse=2&jockey_id=42&q=search",
            "q=other&horse=2&horse=1&history_limit=59&race_id=1",
            "race_id=1&history_limit=12",
            "race_id=1&history_limit=60",
            "race_id=1&start=2026-07-01&end=2026-08-20",
        ):
            assert client.get(f"{CSV}?{params}").status_code == 200

    assert [params["history_limit"] for params, _ in loads] == [12, 60, 12]
    assert [params["start"] for params, _ in loads] == [None, None, date(2026, 7, 1)]


def test_short_rollback_setting_applies_to_historical_data(tmp_path, analysis_cache, monkeypatch):
    app_module, clock, loads = analysis_cache
    monkeypatch.setenv("MAPILOG_HISTORICAL_ANALYSIS_DATA_TTL_SECONDS", "20")
    with TestClient(app_module.create_app(seeded_session(tmp_path))) as client:
        assert client.get(f"{CSV}?date={OLD_DAY}").status_code == 200
        assert client.get(f"{CSV}?date={OLD_DAY}").status_code == 200
        assert len(loads) == 1
        clock[0] += 20
        assert client.get(f"{CSV}?date={OLD_DAY}").status_code == 200
        assert len(loads) == 2


def test_historical_sweep_cannot_evict_live_analysis(analysis_cache, monkeypatch):
    app_module, _, _ = analysis_cache
    calls = []

    def load_page(_session, *, race_date, **_params):
        calls.append(race_date)
        day = race_date.isoformat()
        race = AnalysisRace(1, day, "제주", 2, 1, "13:00", 900, "제6등급", "일반", 1,
                            status="completed")
        return RaceAnalysisPage([race], race, [], (), [], {}, selected_date=day)

    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "1")
    monkeypatch.setitem(request_policy._QUOTAS, "csv", (300, 300))
    monkeypatch.setitem(request_policy._QUOTAS, "expensive", (300, 300))
    monkeypatch.setattr(app_module, "load_race_analysis_page", load_page)
    with TestClient(app_module.create_app(nullcontext)) as client:
        assert client.get(f"{CSV}?date={TODAY}").status_code == 200
        for offset in range(270):
            day = OLD_DAY - timedelta(days=offset)
            assert client.get(f"{CSV}?date={day}").status_code == 200
        assert client.get(f"{CSV}?date={TODAY}").status_code == 200
        assert client.get(f"{CSV}?date={OLD_DAY}").status_code == 200

    assert calls.count(TODAY) == 1
    assert calls.count(OLD_DAY) == 2

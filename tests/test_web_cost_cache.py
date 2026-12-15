"""Cache reuse, live freshness and crawler access on the real middleware stack."""

import importlib
from datetime import date
from urllib.robotparser import RobotFileParser

import pytest
from fastapi import Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient
from test_dashboard import seeded_session
from test_web_security_integration import middleware_client

from horse_racing.db.models import Race
from horse_racing.web.app import create_app
from horse_racing.web.crawler_policy import BLOCKED_BULK_CRAWLERS


@pytest.fixture
def cache_clock(monkeypatch):
    app_module = importlib.import_module("horse_racing.web.app")
    security_module = importlib.import_module("horse_racing.web.security")
    clock = [1000.0]
    monkeypatch.setattr(app_module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(security_module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(app_module.random, "random", lambda: 1.0)
    monkeypatch.setattr(app_module, "today_seoul", lambda: date(2026, 11, 22))
    return clock


@pytest.mark.parametrize("path", ["/races/1", "/analysis?race_id=1&tab=forecast"])
@pytest.mark.parametrize("status,race_date,long_cache", [
    ("completed", date(2026, 11, 19), True),
    ("completed", date(2026, 11, 21), False),
    ("completed", date(2026, 11, 22), False),
    ("scheduled", date(2026, 11, 23), False),
])
def test_live_races_refresh_while_older_completed_pages_are_reused(
    tmp_path, cache_clock, path, status, race_date, long_cache,
):
    factory = seeded_session(tmp_path)
    with factory() as session:
        race = session.get(Race, 1)
        race.status = status
        race.race_date_local = race_date
        session.commit()
    with TestClient(create_app(factory)) as client:
        first = client.get(path)
        again = client.get(path)
        assert first.status_code == again.status_code == 200
        assert first.headers["x-mapilog-cache"] == "MISS"
        assert again.headers["x-mapilog-cache"] == "HIT"
        assert first.content == again.content

        cache_clock[0] += 21
        next_response = client.get(path)
        assert next_response.status_code == 200
        assert next_response.headers["x-mapilog-cache"] == ("HIT" if long_cache else "MISS")
        cache_clock[0] += 301
        assert client.get(path).headers["x-mapilog-cache"] == "MISS"


def test_horse_response_cache_reuses_a_full_minute_then_refreshes(cache_clock):
    calls = []

    async def render():
        calls.append(True)
        return PlainTextResponse(f"public horse profile {len(calls)}")

    with middleware_client(render) as client:
        assert client.get("/horses/003001").headers["x-mapilog-cache"] == "MISS"
        cache_clock[0] += 45
        assert client.get("/horses/003001").headers["x-mapilog-cache"] == "HIT"
        assert len(calls) == 1
        cache_clock[0] += 16
        response = client.get("/horses/003001")
        assert response.headers["x-mapilog-cache"] == "MISS"
        assert response.text.endswith("2")


def test_normal_page_rotation_does_not_evict_the_first_large_response():
    calls = []

    async def render(request: Request):
        calls.append(request.url.path)
        return PlainTextResponse(request.url.path + " " + "x" * (128 * 1024))

    with middleware_client(render) as client:
        for index in range(1, 51):
            assert client.get(f"/races/{index}").status_code == 200
        first_again = client.get("/races/1")
        assert first_again.headers["x-mapilog-cache"] == "HIT"
    assert len(calls) == 50


def test_large_valid_analysis_responses_are_cached():
    calls = []

    async def render():
        calls.append(True)
        return PlainTextResponse("x" * (768 * 1024))

    with middleware_client(render) as client:
        first = client.get("/analysis?race_id=1&tab=field")
        second = client.get("/analysis?race_id=1&tab=field")
    assert first.status_code == second.status_code == 200
    assert second.headers["x-mapilog-cache"] == "HIT"
    assert first.content == second.content
    assert len(calls) == 1


def test_analytics_identifiers_do_not_disable_public_html_reuse():
    calls = []

    async def render(request: Request):
        calls.append(True)
        return PlainTextResponse("public profile")

    with middleware_client(render) as client:
        client.get("/horses/003001", headers={"Cookie": "_ga=visitor-one; _ga_SITE=one"})
        second = client.get("/horses/003001", headers={"Cookie": "_ga=visitor-two"})
        private = client.get("/horses/003001", headers={"Cookie": "_ga=one; session=private"})
        assert second.headers["x-mapilog-cache"] == "HIT"
        assert "x-mapilog-cache" not in private.headers
    assert len(calls) == 2


@pytest.mark.parametrize("agent", BLOCKED_BULK_CRAWLERS)
def test_bulk_collectors_are_rejected_before_routes_even_after_cache_warmup(agent):
    calls = []

    async def render():
        calls.append(True)
        return PlainTextResponse("public result")

    with middleware_client(render) as client:
        assert client.get("/races/1").status_code == 200
        response = client.get("/races/1", headers={"User-Agent": f"{agent}/1.0"})
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert "x-mapilog-cache" not in response.headers
    assert len(calls) == 1


@pytest.mark.parametrize("agent", ["Googlebot/2.1", "Google-InspectionTool/1.0", "Yeti/1.1"])
def test_google_and_naver_can_collect_pages_and_sitemaps(agent):
    def forbidden_database():
        raise AssertionError("robots.txt and static sitemap must not open a database")

    with TestClient(create_app(forbidden_database)) as client:
        robots = client.get("/robots.txt", headers={"User-Agent": agent})
        assert robots.status_code == 200
        parser = RobotFileParser()
        parser.parse(robots.text.splitlines())
        assert parser.can_fetch(agent, "https://mapilog.xyz/races/1")
        assert parser.can_fetch(agent, "https://mapilog.xyz/horses/003001")
        assert client.get("/sitemap.xml", headers={"User-Agent": agent}).status_code == 200
        assert client.get("/guide", headers={"User-Agent": agent}).status_code == 200
        for collector in BLOCKED_BULK_CRAWLERS:
            assert not parser.can_fetch(collector, "https://mapilog.xyz/races/1")

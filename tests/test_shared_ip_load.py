"""Offline shared-NAT integration exercise; no network or production DB use."""

import asyncio
from collections import Counter

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from scripts.verify_shared_ip_load import _CloudflareTransport, run_shared_ip_load


@pytest.mark.parametrize("simulate_cloudflare", [False, True], ids=["direct", "cloudflare"])
def test_one_hundred_browser_journeys_share_a_peer_ip(tmp_path, simulate_cloudflare) -> None:
    report = asyncio.run(
        run_shared_ip_load(
            tmp_path,
            client_count=100,
            simulated_latency_seconds=0.001,
            simulate_cloudflare=simulate_cloudflare,
        )
    )

    assert report["client_count"] == 100
    assert report["peer_ip_count"] == 1
    assert report["simulate_cloudflare"] is simulate_cloudflare
    assert report["database"]["database_kind"] == "seeded local SQLite"
    assert report["database"]["web_read_only_guard"] is True
    assert report["database"]["max_active_session_contexts"] <= 3
    assert report["database"]["select_statements"] > 0
    assert report["layout_cache_bypass_dashboard_loader_calls"] == 2
    assert report["asset_cache_control"] == "public, max-age=3600"
    assert report["asset_revalidation_status"] in {200, 304}
    assert report["warmup_home_requests"] == 2
    assert 0 <= report["warmup_dashboard_loader_calls"] <= 2

    cold = report["journey_phases"]["cold"]
    warm = report["journey_phases"]["warm"]
    for phase in (cold, warm):
        assert phase["request_count"] >= 700
        assert phase["completed_browser_journeys"] == 100
        assert phase["p95_journey_ms"] >= phase["p50_journey_ms"]

    requests = report["route_request_counts"]
    origin_requests = report["origin_route_request_counts"]
    status_counts = report["route_status_counts"]
    for phase in ("cold", "warm"):
        assert status_counts[f"{phase}:home"] == {"200": 100}
        assert requests[f"{phase}:race_detail"] == 300
    if not simulate_cloudflare:
        assert report["shared_visitor_ip"] == report["shared_peer_ip"]
        assert report["functional_probe_gap_seconds"] == 1.0
        assert report["simulated_static_cache_hits"] == 0
        assert origin_requests == requests
        for phase, metrics in (("cold", cold), ("warm", warm)):
            assert status_counts[f"{phase}:asset"]["429"] > 0
            assert metrics["error_status_counts"] == {"429": metrics["429_count"]}
        return

    assert report["shared_visitor_ip"] != report["shared_peer_ip"]
    assert report["simulated_static_cache_hits"] > 0
    assert 0 < origin_requests["cold:asset"] < requests["cold:asset"]
    assert origin_requests["warm:asset"] == 0
    assert status_counts["cold:asset"] == {"200": requests["cold:asset"]}
    assert status_counts["warm:asset"] == {"304": requests["warm:asset"]}
    assert status_counts["asset_revalidation"] == {"200": 1, "304": 1}
    assert status_counts["cold:race_detail"] == {"200": 300}
    assert status_counts["warm:race_detail"] == {"200": 300}
    for route, count in requests.items():
        if route not in {"cold:asset", "warm:asset", "asset_revalidation"}:
            assert origin_requests[route] == count
    for phase in (cold, warm):
        assert phase["429_count"] == 0
        assert phase["error_status_counts"] == {}
    assert cold["loader_calls"]["load_calendar_index"] == 1
    assert cold["loader_calls"]["load_race_analysis_page"] == 10
    assert warm["loader_calls"]["load_calendar_index"] == 0
    assert warm["loader_calls"]["load_race_analysis_page"] == 0
    assert warm["select_statements"] <= cold["select_statements"]
    assert warm["loader_calls"].get("load_home_data", 0) == 0


def test_cloudflare_caches_only_public_static_responses() -> None:
    origin_requests: Counter[str] = Counter()

    async def origin(request: Request) -> PlainTextResponse:
        assert request.headers.getlist("X-Mapilog-Origin-Token") == ["local-test-token"]
        assert request.headers.getlist("CF-Connecting-IP") == ["192.0.2.30"]
        path = request.url.path
        origin_requests[path] += 1
        response = PlainTextResponse(
            request.url.query,
            headers={"Cache-Control": "public, max-age=3600", "ETag": '"test"'},
        )
        if path == "/static/private.css":
            response.headers["Cache-Control"] = "private, no-store"
        if path == "/static/cookie.css":
            response.set_cookie("test", "value")
        return response

    async def exercise() -> None:
        app = Starlette(routes=[Route("/{path:path}", origin)])
        transport = _CloudflareTransport(app=app, origin_token="local-test-token")
        async with httpx.AsyncClient(transport=transport, base_url="https://local.test") as client:
            first = await client.get(
                "/static/public.css?v=1",
                headers={
                    "X-Mapilog-Origin-Token": "replaced",
                    "CF-Connecting-IP": "198.51.100.1",
                },
            )
            assert first.text == "v=1"
            cached = await client.get(
                "/static/public.css?v=1", headers={"If-None-Match": first.headers["ETag"]}
            )
            assert cached.status_code == 304
            assert cached.content == b""
            assert origin_requests["/static/public.css"] == 1
            assert (await client.get("/static/public.css?v=2")).text == "v=2"
            await client.get("/static/public.css?v=1", headers={"Authorization": "Bearer test"})
            assert origin_requests["/static/public.css"] == 3

            for path in ("/static/private.css", "/static/cookie.css", "/robots.txt"):
                for _ in range(2):
                    assert (await client.get(path)).status_code == 200
                assert origin_requests[path] == 2

    asyncio.run(exercise())

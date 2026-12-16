#!/usr/bin/env python3
"""Compare /analysis admission and HTML caching in an offline FastAPI app.

Run both versions with the same command and select the source using PYTHONPATH:
    PYTHONPATH=src .venv/bin/python scripts/benchmark_web_history.py

The route substitutes a fixed async delay for database and rendering work. The
origin guard, request limits, admission, HTML cache, and compression are real.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import io
import json
from collections import Counter
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import quantiles
from time import perf_counter
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

NAT_IP = "198.51.100.9"
ORIGIN_TOKEN = "local-benchmark-origin-token-only"
HISTORY_REQUESTS = 2500
HISTORY_WORKERS = 90
LATEST_PROBES = 10
POPULAR_RACE_ID = 1
PAGE_CONTENT = "<p>마필로그 분석 페이지의 고정 로컬 응답입니다.</p>" * 100


def forbid_database() -> None:
    raise AssertionError("The offline benchmark must not open a database")


@dataclass
class Workload:
    requests_in_flight: int = 0
    peak_requests_in_flight: int = 0
    history_in_flight: int = 0
    active_history_loads: int = 0
    peak_history_loads: int = 0
    history_loads: int = 0
    latest_loads: int = 0
    history_started: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(frozen=True)
class Sample:
    status: int
    duration_ms: float
    cache: str
    content_matches: bool
    controlled_throttle: bool
    history_in_flight_at_start: int


def race_marker(day: date, race_id: int) -> str:
    return f'data-race="{race_id}" data-date="{day}"'


def benchmark_app(create_app, today: date, delay_s: float) -> tuple[FastAPI, Workload]:
    from horse_racing.web.cache_policy import race_response_cache_ttl

    client_rate_key = importlib.import_module("horse_racing.web.app")._client_rate_key
    app = create_app(session_factory=forbid_database)
    analysis_index = next(
        index
        for index, route in enumerate(app.router.routes)
        if getattr(route, "path", None) == "/analysis"
    )
    state = Workload()

    @app.get("/analysis", response_class=HTMLResponse)
    async def analysis(request: Request, date: date, race_id: int) -> HTMLResponse:
        if client_rate_key(request) != request.headers["cf-connecting-ip"]:
            raise AssertionError("The origin guard did not verify the simulated client IP")
        historical = date < today - timedelta(days=1)
        if historical:
            state.history_loads += 1
            state.active_history_loads += 1
            state.peak_history_loads = max(state.peak_history_loads, state.active_history_loads)
        else:
            state.latest_loads += 1
        try:
            await asyncio.sleep(delay_s)
        finally:
            if historical:
                state.active_history_loads -= 1
        request.state.response_cache_ttl = race_response_cache_ttl(
            date.isoformat(),
            "completed" if historical else "scheduled",
            today=today,
        )
        return HTMLResponse(
            f"<!doctype html><main {race_marker(date, race_id)}>{PAGE_CONTENT}</main>"
        )

    # Keep /analysis ahead of the application's general /{kind_slug} route.
    app.router.routes[analysis_index] = app.router.routes.pop()
    return app, state


def local_client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=app,
            client=("10.0.0.1", 50000),
            raise_app_exceptions=False,
        ),
        base_url="https://benchmark.invalid",
        headers={"X-Mapilog-Origin-Token": ORIGIN_TOKEN, "User-Agent": "Mozilla/5.0"},
        trust_env=False,
    )


async def measure(
    client: httpx.AsyncClient,
    state: Workload,
    *,
    ip: str = NAT_IP,
    race: tuple[date, int] | None = None,
    public_page: tuple[str, str] | None = None,
    user_agent: str = "Mozilla/5.0",
    history_burst: bool = False,
) -> Sample:
    if race is None:
        assert public_page is not None
        path, expected_content = public_page
        params = None
    else:
        day, race_id = race
        path, expected_content = "/analysis", race_marker(day, race_id)
        params = {"date": day.isoformat(), "race_id": str(race_id)}
    overlap = state.history_in_flight
    state.requests_in_flight += 1
    state.history_in_flight += int(history_burst)
    if history_burst:
        state.history_started.set()
    state.peak_requests_in_flight = max(state.peak_requests_in_flight, state.requests_in_flight)
    started = perf_counter()
    try:
        response = await client.get(
            path,
            params=params,
            headers={"CF-Connecting-IP": ip, "User-Agent": user_agent},
        )
        duration_ms = (perf_counter() - started) * 1000
    finally:
        state.requests_in_flight -= 1
        state.history_in_flight -= int(history_burst)
    retry_after = response.headers.get("Retry-After", "")
    controlled_throttle = (
        history_burst
        and response.status_code == 429
        and retry_after.isdecimal()
        and int(retry_after) > 0
        and response.headers.get("Cache-Control") == "no-store"
    )
    return Sample(
        response.status_code,
        duration_ms,
        response.headers.get("X-Mapilog-Cache", "BYPASS"),
        response.status_code == 200 and expected_content in response.text,
        controlled_throttle,
        overlap,
    )


def summarize(samples: list[Sample]) -> dict:
    elapsed = [sample.duration_ms for sample in samples]
    statuses = Counter(str(sample.status) for sample in samples)
    p95 = quantiles(elapsed, n=100, method="inclusive")[94] if len(elapsed) > 1 else elapsed[0]
    return {
        "requests": len(samples),
        "status": dict(statuses),
        "success": sum(sample.content_matches for sample in samples),
        "cache": dict(Counter(sample.cache for sample in samples)),
        "controlled_429": sum(sample.controlled_throttle for sample in samples),
        "unexpected_429": sum(
            sample.status == 429 and not sample.controlled_throttle for sample in samples
        ),
        "5xx": sum(sample.status >= 500 for sample in samples),
        "unexpected_responses": sum(
            not (sample.content_matches or sample.controlled_throttle) for sample in samples
        ),
        "p95_ms": round(p95, 2),
        "max_ms": round(max(elapsed), 2),
    }


async def normal_readers(create_app, today: date, delay_s: float) -> dict:
    app, state = benchmark_app(create_app, today, delay_s)
    async with local_client(app) as client:
        samples = await asyncio.gather(
            *[measure(client, state, race=(today, POPULAR_RACE_ID)) for _ in range(100)]
        )
    return {
        **summarize(samples),
        "route_loads": state.latest_loads,
        "peak_requests_in_flight": state.peak_requests_in_flight,
    }


async def mixed_readers(create_app, today: date, delay_s: float) -> dict:
    app, state = benchmark_app(create_app, today, delay_s)
    work = iter(range(HISTORY_REQUESTS))
    history_samples = []

    async def history_worker(client: httpx.AsyncClient) -> None:
        for index in work:
            day = today - timedelta(days=2 + index // 10)
            history_samples.append(
                await measure(
                    client,
                    state,
                    race=(day, 1000 + index),
                    ip=f"2001:db8:{index + 1:x}::1",
                    history_burst=True,
                )
            )

    async def latest_probe(client: httpx.AsyncClient, race_id: int) -> tuple[Sample, Sample]:
        warm = await measure(client, state, race=(today, POPULAR_RACE_ID))
        cold = await measure(client, state, race=(today, race_id))
        return warm, cold

    async with local_client(app) as client:
        warmup = await measure(client, state, race=(today, POPULAR_RACE_ID))
        started = perf_counter()
        async with asyncio.TaskGroup() as tasks:
            for _ in range(HISTORY_WORKERS):
                tasks.create_task(history_worker(client))
            await asyncio.wait_for(state.history_started.wait(), timeout=3)
            latest_samples = await asyncio.gather(
                *[latest_probe(client, 2 + index) for index in range(LATEST_PROBES)]
            )
        duration_s = perf_counter() - started
    warm_samples, cold_samples = map(list, zip(*latest_samples, strict=True))
    return {
        "warmup": summarize([warmup]),
        "history": {
            **summarize(history_samples),
            "route_loads": state.history_loads,
            "peak_concurrent_route_loads": state.peak_history_loads,
        },
        "latest_warm": summarize(warm_samples),
        "latest_cold": summarize(cold_samples),
        "latest_probes_during_history": sum(
            sample.history_in_flight_at_start > 0 for sample in warm_samples + cold_samples
        ),
        "peak_requests_in_flight": state.peak_requests_in_flight,
        "duration_s": round(duration_s, 2),
    }


async def search_crawlers(create_app, today: date, delay_s: float) -> dict:
    app, state = benchmark_app(create_app, today, delay_s)
    results = {}
    async with local_client(app) as client:
        for index, agent in enumerate(("Googlebot", "bingbot", "Yeti", "OAI-SearchBot"), start=1):
            headers = {"ip": f"203.0.113.{index}", "user_agent": f"Mozilla/5.0 ({agent}/2.1)"}
            samples = {
                "robots": await measure(
                    client,
                    state,
                    public_page=("/robots.txt", "User-agent: *"),
                    **headers,
                ),
                "sitemap": await measure(
                    client,
                    state,
                    public_page=("/sitemap.xml", "<urlset"),
                    **headers,
                ),
                "latest": await measure(client, state, race=(today, POPULAR_RACE_ID), **headers),
                "history": await measure(
                    client,
                    state,
                    race=(today - timedelta(days=20), 1001),
                    **headers,
                ),
            }
            results[agent] = {
                "paths": {name: sample.status for name, sample in samples.items()},
                **summarize(list(samples.values())),
            }
    return results


async def run(create_app, today: date, delay_s: float) -> dict:
    return {
        "normal_shared_nat": await normal_readers(create_app, today, delay_s),
        "mixed": await mixed_readers(create_app, today, delay_s),
        "search_crawlers": await search_crawlers(create_app, today, delay_s),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", type=int, default=30, help="fixed route delay (1–40 ms)")
    args = parser.parse_args()
    if not 1 <= args.delay_ms <= 40:
        parser.error("--delay-ms must be between 1 and 40")

    from horse_racing import config
    from horse_racing.web import database

    logs = io.StringIO()
    with (
        patch.dict(
            "os.environ",
            {
                "MAPILOG_ORIGIN_TOKEN": ORIGIN_TOKEN,
                "MAPILOG_REQUIRE_ORIGIN_TOKEN": "1",
                "MAPILOG_ORIGIN_HTTPS": "1",
                "MAPILOG_CLIENT_IP_HEADER": "cf-connecting-ip",
                "TRUSTED_PROXY_CIDRS": "10.0.0.0/8",
            },
        ),
        patch.object(config, "get_settings", config.Settings.model_construct),
        patch.object(database, "get_web_session_factory", lambda: forbid_database),
        redirect_stdout(logs),
    ):
        module = importlib.import_module("horse_racing.web.app")
        today = module.today_seoul()
        report = asyncio.run(run(module.create_app, today, args.delay_ms / 1000))
    report = {
        "app_source": module.__file__,
        "seoul_date": today.isoformat(),
        "synthetic_route_delay_ms": args.delay_ms,
        **report,
    }
    events = (json.loads(line) for line in logs.getvalue().splitlines() if line.startswith("{"))
    report["sampled_policy_denials"] = [
        event for event in events if event.get("event") == "request_policy_denied"
    ]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    groups = [
        report["normal_shared_nat"],
        *report["search_crawlers"].values(),
        *[report["mixed"][name] for name in ("warmup", "history", "latest_warm", "latest_cold")],
    ]
    return int(any(group["unexpected_responses"] for group in groups))


if __name__ == "__main__":
    raise SystemExit(main())

"""Cold analysis traffic is bounded independently of shared client addresses."""

import asyncio
from datetime import date, timedelta

import pytest
from fastapi import Request
from fastapi.responses import PlainTextResponse
from test_web_security_integration import middleware_client

from horse_racing.web import history_guard
from horse_racing.web.history_guard import HistoryGuard

TODAY = date(2026, 12, 16)
PAST = "2003-01-11"


def test_history_identity_comes_from_server_resolved_cards():
    guard = HistoryGuard()
    assert not guard.needs_limit({}, today=TODAY)
    assert guard.needs_limit({"race_id": "10"}, today=TODAY)
    guard.remember(10, TODAY, today=TODAY)
    guard.remember(11, date.fromisoformat(PAST), today=TODAY)
    assert not guard.needs_limit({"race_id": "10"}, today=TODAY)
    assert not guard.needs_limit({"race_id": "10"}, today=TODAY + timedelta(days=1))
    assert guard.needs_limit({"race_id": "10"}, today=TODAY + timedelta(days=2))
    assert guard.needs_limit({"race_id": "11"}, today=TODAY)
    assert guard.needs_limit({"race_id": "10", "date": PAST}, today=TODAY)
    assert not guard.needs_limit({"date": "2026-12-15"}, today=TODAY)
    assert guard.needs_limit({"date": "2026-12-14"}, today=TODAY)


def test_cold_archive_budget_preserves_caches_and_live_traffic(monkeypatch, capsys):
    now = [100.0]
    monkeypatch.setattr(history_guard, "monotonic", lambda: now[0])
    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "0")
    calls = []

    async def handler(request: Request):
        calls.append(request.url.path)
        return PlainTextResponse("public")

    with middleware_client(handler) as client:
        for number in range(1, HistoryGuard.BURST + 1):
            assert client.get(f"/analysis?date={PAST}&race_id={number}").status_code == 200
        hit = client.get(f"/analysis?race_id=1&date={PAST}")
        assert hit.headers["x-mapilog-cache"] == "HIT"
        for path in (
            f"/analysis?date={PAST}&race_id=500", "/analysis?race_id=501&tab=memo",
            f"/analysis?date={PAST}&q=personal", f"/api/analysis/export.csv?date={PAST}",
        ):
            denied = client.get(path, headers={"User-Agent": "Googlebot/2.1"})
            assert denied.status_code == 429
            assert denied.headers["retry-after"] == "2"
            assert denied.headers["cache-control"] == "no-store"
            assert "x-mapilog-cache" not in denied.headers
        assert len(calls) == HistoryGuard.BURST
        phone = {"User-Agent": "Mozilla/5.0 iPhone"}
        assert client.get("/races/500", headers=phone).status_code == 429
        assert client.get("/races/500?view=full", headers=phone).status_code == 200
        assert client.get("/races/500").status_code == 200
        for path in ("/analysis", "/analysis?date=2099-12-31", "/schedule", "/sitemap.xml"):
            assert client.get(path).status_code == 200
        now[0] += 2
        assert client.get(f"/analysis?date={PAST}&race_id=500").status_code == 200
    output = capsys.readouterr().out
    assert '"reason":"history_rate"' in output
    assert PAST not in output and "personal" not in output


def test_schedule_primes_live_ids_even_if_history_limited(tmp_path, monkeypatch):
    import importlib

    from fastapi.testclient import TestClient
    from test_dashboard import seeded_session

    module = importlib.import_module("horse_racing.web.app")
    monkeypatch.setattr(module, "today_seoul", lambda: date(2026, 8, 21))
    monkeypatch.setattr(HistoryGuard, "BURST", 0)
    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "0")
    with TestClient(module.create_app(seeded_session(tmp_path))) as client:
        assert client.get("/schedule?date=2026-08-21").status_code == 200
        assert client.get("/analysis?race_id=1").status_code == 200
        assert client.get("/races/1?layout=mobile").status_code == 200
        assert client.get("/analysis?race_id=3").status_code == 429


def test_cancelled_history_waiter_does_not_leak_capacity():
    async def exercise():
        guard = HistoryGuard()

        async def load():
            async with guard.admit() as result:
                return result

        async with guard.admit() as first:
            assert first is None
            waiting = [asyncio.create_task(load()) for _ in range(HistoryGuard.MAX_PENDING_READS)]
            await asyncio.sleep(0)
            refused = await load()
            assert refused.status_code == 429
            assert refused.policy_diagnostics["reason"] == "history_concurrency"
            waiting[0].cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting[0]
        assert await asyncio.gather(*waiting[1:]) == [None] * (HistoryGuard.MAX_PENDING_READS - 1)
        assert await load() is None

    asyncio.run(exercise())


def test_history_waits_are_bounded_and_reusable_after_timeout(monkeypatch):
    monkeypatch.setattr(HistoryGuard, "MAX_PENDING_VARIANTS", 2)
    monkeypatch.setattr(HistoryGuard, "VARIANT_WAIT_SECONDS", 0.03)
    monkeypatch.setattr(HistoryGuard, "READ_WAIT_SECONDS", 0.03)

    async def exercise():
        guard = HistoryGuard()

        async def alternate():
            async with guard.order_variants("shared") as result:
                return result

        async with guard.order_variants("shared") as first:
            assert first is None
            cancelled = asyncio.create_task(alternate())
            await asyncio.sleep(0)
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
            timeout = await alternate()
            assert timeout.policy_diagnostics["reason"] == "history_lock"
            async with guard.order_variants("independent") as other:
                assert other is None
        assert await alternate() is None

        async with guard.admit() as first:
            assert first is None
            async with guard.admit() as timeout:
                assert timeout.policy_diagnostics["reason"] == "history_concurrency"
        async with guard.admit() as next_read:
            assert next_read is None

    asyncio.run(exercise())


def test_history_variants_use_one_data_load_and_keep_distinct_read_budget(tmp_path, monkeypatch):
    import importlib

    import httpx
    from test_dashboard import seeded_session

    module = importlib.import_module("horse_racing.web.app")
    monkeypatch.setattr(module, "today_seoul", lambda: TODAY)
    monkeypatch.setattr(history_guard, "monotonic", lambda: 100.0)
    monkeypatch.setattr(HistoryGuard, "BURST", 1)
    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "0")
    original = module.load_race_analysis_page
    loads = []

    def load(*args, **kwargs):
        loads.append(kwargs["race_id"])
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "load_race_analysis_page", load)
    factory = seeded_session(tmp_path)

    async def exercise():
        transport = httpx.ASGITransport(app=module.create_app(factory))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://test.invalid",
        ) as client:
            field, records, fragment, compact = await asyncio.gather(
                client.get("/analysis?race_id=1&tab=field"),
                client.get("/analysis?race_id=1&tab=records&history_limit=10"),
                client.get("/analysis?race_id=1&tab=pace", headers={
                    "X-Analysis-Fragment": "workspace",
                }),
                client.get("/races/1", headers={"User-Agent": "Mozilla/5.0 iPhone"}),
            )
            for response in (field, records, fragment, compact):
                assert response.status_code == 200
            assert 'data-analysis-tab-current="field"' in field.text
            assert 'data-analysis-tab-current="records"' in records.text
            assert fragment.headers["x-analysis-fragment"] == "workspace"
            assert loads == [1]
            for path in (
                "/analysis?race_id=2", "/analysis?race_id=1&history_limit=60",
                "/analysis?race_id=1&q=private", "/api/analysis/export.csv?race_id=1",
            ):
                denied = await client.get(path)
                assert denied.status_code == 429
                assert denied.headers["cache-control"] == "no-store"
                assert denied.headers["retry-after"] == "2"
            assert (await client.get("/analysis?race_id=1&tab=field")).headers[
                "x-mapilog-cache"
            ] == "HIT"
            assert loads == [1]

    asyncio.run(exercise())


def test_simulated_29_minute_sweep_has_a_bounded_per_instance_budget(monkeypatch):
    # Replay the measured average rate on a virtual clock, with no actual sleeps.
    clock = [0.0]
    monkeypatch.setattr(history_guard, "monotonic", lambda: clock[0])

    async def exercise():
        guard = HistoryGuard()
        allowed = 0
        for index in range(2500):
            clock[0] = index * 29 * 60 / 2500
            async with guard.admit() as refusal:
                if refusal is None:
                    allowed += 1
                else:
                    assert refusal.status_code == 429
        return allowed

    assert asyncio.run(exercise()) == 881


def test_cold_sweep_cannot_evict_hot_page(monkeypatch):
    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "1")

    async def handler(request: Request):
        return PlainTextResponse("x" * (400 * 1024))

    with middleware_client(handler) as client:
        assert client.get("/analysis").headers["x-mapilog-cache"] == "MISS"
        for number in range(1, 90):
            assert client.get(f"/analysis?date={PAST}&race_id={number}").status_code == 200
        assert client.get("/analysis").headers["x-mapilog-cache"] == "HIT"
        old = client.get(f"/analysis?date={PAST}&race_id=1")
        assert old.headers["x-mapilog-cache"] == "MISS"


def test_shared_nat_live_tabs_survive_real_sqlite_history_burst(tmp_path, monkeypatch):
    """Render real pages for 100 readers of today's card and 70 older cold URLs."""
    import importlib

    import httpx
    from test_dashboard import seeded_session

    from horse_racing.db.models import Horse, Race, RaceEntry, RaceResult

    app_module = importlib.import_module("horse_racing.web.app")
    analysis = importlib.import_module("horse_racing.web.race_analysis")
    today = date(2026, 8, 21)
    monkeypatch.setattr(app_module, "today_seoul", lambda: today)
    monkeypatch.setattr(analysis, "today_seoul", lambda: today)
    monkeypatch.setenv("MAPILOG_DISABLE_HISTORY_LIMIT", "0")
    monkeypatch.setattr(history_guard, "monotonic", lambda: 0)
    factory = seeded_session(tmp_path)
    tabs = ("forecast", "field", "pace", "memo", "overview", "records")

    def old_day(index):
        return today - timedelta(days=5 + index)

    with factory.begin() as session:
        current = session.get(Race, 1)
        course = current.racecourse
        horse = session.get(Horse, 1)
        for index in range(70):
            race = Race(
                id=1000 + index, racecourse=course, race_date_local=old_day(index),
                race_number=1, grade="제6등급", race_name="일반", distance_m=900,
                scheduled_at_ms=current.scheduled_at_ms - 86400000 * (5 + index),
                status="completed",
            )
            entry = RaceEntry(race=race, horse=horse, horse_number=1)
            session.add_all([race, entry, RaceResult(race_entry=entry, finish_position=1)])

    async def exercise():
        app = app_module.create_app(factory)
        transport = httpx.ASGITransport(app=app, client=("192.0.2.2", 50000))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://test.invalid",
        ) as client:
            async def read(index, *, archive):
                tab = "field" if archive else tabs[index % len(tabs)]
                race_id = 1000 + index if archive else 1
                day = old_day(index) if archive else today
                params = {"date": str(day), "race_id": race_id, "tab": tab}
                agent = "Mozilla/5.0 iPhone" if index % 7 < 3 else "Mozilla/5.0"
                response = await client.get(
                    "/analysis", params=params, headers={"User-Agent": agent}
                )
                if response.status_code == 200:
                    assert f'data-race-id="{race_id}"' in response.text
                    assert f'data-analysis-tab-current="{tab}"' in response.text
                else:
                    assert archive and response.status_code == 429
                    assert response.headers["retry-after"]
                return response.status_code

            old = asyncio.gather(*(read(i, archive=True) for i in range(70)))
            await asyncio.sleep(0)
            live = await asyncio.gather(*(read(i, archive=False) for i in range(100)))
            assert live == [200] * 100
            assert 1 <= (await old).count(200) <= HistoryGuard.BURST

    asyncio.run(exercise())

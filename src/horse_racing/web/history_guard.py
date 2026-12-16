"""Limit expensive analysis misses across clients, per application instance."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import date
from math import ceil
from threading import Lock
from time import monotonic

from starlette.responses import PlainTextResponse, Response

from horse_racing.web.cache_policy import is_historical_race_date
from horse_racing.web.security import BoundedAsyncGate, BoundedTTLCache


class HistoryGuard:
    """Reserve two of the three DB slots for work outside historical analysis.

    Only a miss enters this gate. A small burst allows ordinary tab changes.
    Each accepted miss costs one token, regardless of IP or user-agent.
    """

    BURST = 12
    REFILL_SECONDS = 2.0

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled
        self._slots = BoundedAsyncGate(limit=1, max_waiters=3, wait_timeout=1.0)
        self._lock = Lock()
        self._updated = monotonic()
        self._tokens = float(self.BURST)
        self._recent = BoundedTTLCache[int, date](
            max_entries=512, max_bytes=512, size_of=lambda _: 1,
        )

    def remember(self, race_id: int, day: date, *, today: date) -> None:
        # Use only server-resolved cards, never client assertions about a race ID.
        if not is_historical_race_date(day, today=today) and self._recent.get(race_id) != day:
            self._recent.set(race_id, day, ttl=300)

    def needs_limit(self, params: Mapping[str, str], *, today: date) -> bool:
        if "date" in params:
            try:
                return is_historical_race_date(date.fromisoformat(params["date"]), today=today)
            except ValueError:
                # Let the route validate alternate formats under the same budget.
                return True
        if "race_id" in params:
            # Policy validated the positive integer. A cold, ID-only link uses
            # the bounded queue until the server has confirmed its race date.
            known_day = self._recent.get(int(params["race_id"]))
            return known_day is None or is_historical_race_date(known_day, today=today)
        return False

    def _take_token(self) -> int:
        with self._lock:
            now = monotonic()
            elapsed = max(0.0, now - self._updated)
            self._updated = now
            self._tokens = min(self.BURST, self._tokens + elapsed / self.REFILL_SECONDS)
            if self._tokens < 1:
                return ceil((1 - self._tokens) * self.REFILL_SECONDS)
            self._tokens -= 1
            return 0

    @staticmethod
    def denial(reason: str, retry: int = 2) -> Response:
        response = PlainTextResponse(
            "과거 경주 조회가 많습니다. 잠시 후 다시 시도해 주세요.",
            status_code=429,
            headers={"Cache-Control": "no-store", "Retry-After": str(retry)},
        )
        response.policy_diagnostics = {  # type: ignore[attr-defined]
            "category": "analysis_history",
            "reason": reason,
        }
        return response

    @asynccontextmanager
    async def admit(self) -> AsyncIterator[Response | None]:
        if not self.enabled:
            yield None
            return
        if not await self._slots.acquire():
            yield self.denial("history_concurrency")
            return
        try:
            retry = self._take_token()
            yield self.denial("history_rate", retry) if retry else None
        finally:
            await asyncio.shield(self._slots.release())

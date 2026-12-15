"""Freshness budgets for public read pages; no database or client identity state."""

import re
from datetime import date, timedelta

LIVE_RESPONSE_TTL = 20.0
HORSE_RESPONSE_TTL = 60.0
HISTORICAL_RESPONSE_TTL = 300.0


def response_cache_ttl(path: str) -> float:
    if re.fullmatch(r"/horses/[^/]+", path) and path != "/horses/list":
        return HORSE_RESPONSE_TTL
    if path == "/sitemap-index.xml" or path.startswith("/sitemaps/"):
        return 3600.0
    return LIVE_RESPONSE_TTL


def race_response_cache_ttl(
    race_date: str, status: str, *, today: date,
) -> float:
    """Keep today's, yesterday's and all unfinished races on the live budget.

    An older completed race can reuse rendered HTML for five minutes. The
    analysis data cache beneath it retains its existing 20-second budget.
    """
    try:
        day = date.fromisoformat(race_date)
    except (TypeError, ValueError):
        return LIVE_RESPONSE_TTL
    if status == "completed" and day < today - timedelta(days=1):
        return HISTORICAL_RESPONSE_TTL
    return LIVE_RESPONSE_TTL

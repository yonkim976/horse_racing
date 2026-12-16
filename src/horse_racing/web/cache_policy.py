"""Freshness budgets for public read pages; no database or client identity state."""

import re
from datetime import date, timedelta

LIVE_RESPONSE_TTL = 20.0
HORSE_RESPONSE_TTL = 60.0
HISTORICAL_RESPONSE_TTL = 300.0


def historical_analysis_data_ttl(value: str | None) -> float:
    """Configure the historical data trial, with 20 seconds as the rollback value."""
    if value is None:
        return HISTORICAL_RESPONSE_TTL
    try:
        ttl = int(value)
    except ValueError:
        ttl = 0
    if not LIVE_RESPONSE_TTL <= ttl <= HISTORICAL_RESPONSE_TTL:
        raise ValueError("MAPILOG_HISTORICAL_ANALYSIS_DATA_TTL_SECONDS must be 20 to 300")
    return float(ttl)


def is_historical_race_date(day: date, *, today: date) -> bool:
    return day < today - timedelta(days=1)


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

    An older completed race can reuse rendered HTML for up to five minutes.
    """
    try:
        day = date.fromisoformat(race_date)
    except (TypeError, ValueError):
        return LIVE_RESPONSE_TTL
    if status == "completed" and is_historical_race_date(day, today=today):
        return HISTORICAL_RESPONSE_TTL
    return LIVE_RESPONSE_TTL

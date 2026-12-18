from __future__ import annotations

import asyncio
import csv
import hmac
import json
import os
import random
import re
import secrets
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from threading import Lock
from time import monotonic
from types import SimpleNamespace
from typing import Annotated, TypeVar
from urllib.parse import quote, urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi import Path as PathParameter
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from horse_racing.web.article_admin import create_article_admin_router
from horse_racing.web.cache_policy import (
    LIVE_RESPONSE_TTL,
    historical_analysis_data_ttl,
    is_historical_race_date,
    race_response_cache_ttl,
    response_cache_ttl,
)
from horse_racing.web.crawler_policy import (
    BLOCKED_BULK_CRAWLERS,
    is_bulk_crawler,
    scanner_probe_reason,
)
from horse_racing.web.dashboard import (
    RACE_START_FOCUS_GRACE_MS,
    CalendarIndex,
    calendar_month_options,
    load_calendar_index,
    load_dashboard,
    load_race_follow_schedule,
    race_status,
)
from horse_racing.web.database import get_web_session_factory
from horse_racing.web.distance_benchmarks import BENCHMARK_BANDS
from horse_racing.web.distance_page import GRADE_LABELS, SEOUL_GRADE_LABELS, load_distance_page
from horse_racing.web.editorial_access import configured_reader
from horse_racing.web.editorial_catalog import EditorialCatalog, build_editorial_catalog
from horse_racing.web.editorial_layouts import LAYOUT_TEMPLATES, layout_context
from horse_racing.web.editorial_reader import EditorialReader
from horse_racing.web.entities import (
    DEFAULT_PAGE_SIZE,
    ENTITY_KINDS,
    load_entity_detail,
    load_entity_list,
    load_entity_official_id,
)
from horse_racing.web.feedback import create_feedback_router
from horse_racing.web.formatting import now_seoul_ms, today_seoul
from horse_racing.web.history_guard import HistoryGuard
from horse_racing.web.home_media import (
    GUIDES,
    RACING_GUIDES,
    home_features,
    race_video_chapters,
)
from horse_racing.web.home_page import (
    load_home_data,
    load_home_recent_race,
    load_home_results,
    pending_entry_update_at,
)
from horse_racing.web.horse_directory import GRADE_LABELS as HORSE_GRADE_LABELS
from horse_racing.web.horse_directory import ORIGIN_LABELS
from horse_racing.web.horse_stats import horse_workspace
from horse_racing.web.horse_stories import HORSE_STORIES
from horse_racing.web.insights import load_forecast_page
from horse_racing.web.member_edition import MemberBeta, PublicEdition
from horse_racing.web.member_policy import AGE_VERSION, PRIVACY_VERSION, TERMS_VERSION
from horse_racing.web.people_stats import load_people_stats
from horse_racing.web.predictions import load_prediction_ledger
from horse_racing.web.race_analysis import RaceAnalysisPage, load_race_analysis_page
from horse_racing.web.race_articles import (
    article_preoff_status,
    article_prose_parts,
    article_record_points,
    is_article_slug,
    load_article_connections,
    load_article_summaries,
    load_published_article,
    load_published_article_runner_card,
    load_race_article_href,
    load_race_article_slugs,
)
from horse_racing.web.race_page import load_race_page
from horse_racing.web.racecourse import (
    COURSE_MAP_DISTANCES,
    build_racecourse_map,
    jeju_course_checkpoints,
)
from horse_racing.web.racing_data import load_data_stories
from horse_racing.web.request_policy import RequestPolicy, normalized_query_key
from horse_racing.web.security import (
    ActiveRequestGate,
    AsyncLockCapacityExceeded,
    AsyncLockRegistry,
    BoundedAsyncGate,
    BoundedEventSampler,
    BoundedRequestLimiter,
    BoundedTTLCache,
    SyncLockRegistry,
    bounded_size,
    parse_trusted_proxy_cidrs,
    resolve_client_identity,
    trusted_forwarded_scheme,
)
from horse_racing.web.seo import (
    PUBLIC_SITE_ORIGIN,
    YOUTUBE_CHANNEL,
    EditorialPage,
    is_presentation_parameter,
    search_metadata,
    structured_data,
)
from horse_racing.web.sitemaps import (
    DETAIL_MODELS,
    MAX_PARTITION,
    load_article_sitemap,
    load_detail_sitemap,
    load_distance_sitemap,
    load_sitemap_index,
    xml_document,
)
from horse_racing.web.trial_page import load_running_trial_page

WEB_ROOT = Path(__file__).parent
T = TypeVar("T")
_PUBLIC_CONTACT_EMAIL_RE = re.compile(
    r"(?i)^[A-Z0-9](?:[A-Z0-9._%+-]{0,62}[A-Z0-9])?@"
    r"(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,63}$"
)
# PostgreSQL Integer/SERIAL primary keys are signed 32-bit integers. Official KRA
# identifiers remain strings, including those made entirely of digits.
_MAX_INTERNAL_ID = 2**31 - 1
_NON_PAGE_SECTIONS = frozenset({
    "admin", "api", "docs", "health", "openapi.json", "redoc", "static", "sitemaps",
    "sitemap.xml", "sitemap-index.xml", "robots.txt", "favicon.ico",
})
_MISSING_PAGE = (
    "페이지를 찾을 수 없습니다",
    "주소를 확인하거나 홈에서 원하는 메뉴를 다시 선택해 주세요.",
    "/",
    "홈으로 가기",
)
_MISSING_RACE = (
    "요청하신 경주를 찾을 수 없습니다",
    "일정에서 날짜와 경마장을 확인하고 경주를 다시 선택해 주세요.",
    "/schedule",
    "일정·기록 보기",
)
_MISSING_DETAILS = {
    "races": _MISSING_RACE,
    "analysis": _MISSING_RACE,
    "running-trials": (
        "요청하신 주행심사를 찾을 수 없습니다",
        "일정에서 날짜와 경마장을 확인하고 주행심사를 다시 선택해 주세요.",
        "/schedule",
        "일정·기록 보기",
    ),
    "articles": (
        "분석글을 찾을 수 없습니다",
        "분석글 목록에서 날짜와 경주를 확인해 주세요.",
        "/articles",
        "분석글 목록 보기",
    ),
    "racing-data": (
        "마필로그 노트 글을 찾을 수 없습니다",
        "마필로그 노트 목록에서 주제를 다시 선택해 주세요.",
        "/racing-data",
        "마필로그 노트 목록 보기",
    ),
    "racing-guide": (
        "경마 길라잡이 글을 찾을 수 없습니다",
        "경마 길라잡이 목록에서 주제를 다시 선택해 주세요.",
        "/racing-guide",
        "경마 길라잡이 목록 보기",
    ),
    "stories": (
        "마필 이야기를 찾을 수 없습니다",
        "마필 이야기 목록에서 다른 글을 선택해 주세요.",
        "/stories",
        "마필 이야기 목록 보기",
    ),
}
_SITEMAP_PATHS = (
    "/",
    "/schedule",
    "/guide",
    "/racing-guide",
    *(f"/racing-guide/{guide.number}" for guide in RACING_GUIDES),
    "/stories",
    *(story.href for story in HORSE_STORIES),
    "/analysis",
    "/articles",
    "/racecourses/seoul/distances",
    "/racecourses/jeju/distances",
    "/racecourses/busan/distances",
    "/racecourses/yeongcheon/distances",
    "/racecourses/seoul/course",
    "/racecourses/jeju/course",
    "/racecourses/busan/course",
    "/racecourses/yeongcheon/course",
    "/horses",
    "/jockeys",
    "/trainers",
    "/owners",
)
_MOBILE_UA = re.compile(
    r"Android.+Mobile|iPhone|iPod|webOS|BlackBerry|IEMobile|Opera Mini",
    re.I,
)
_LAYOUT_QUERY_VALUES = frozenset({"mobile", "desktop", "auto"})
_CRAWLER_UA = re.compile(r"bot|crawler|spider|slurp|archiver", re.I)
_RATE_LIMIT_WINDOW_SECONDS = 60.0
_RATE_LIMIT_BURST_SECONDS = 10.0
_HUMAN_REQUESTS_PER_WINDOW = 3600
_HUMAN_REQUESTS_PER_BURST = 1800
_CRAWLER_REQUESTS_PER_WINDOW = 30
_CRAWLER_REQUESTS_PER_BURST = 10
_TRUSTED_PROXY_CIDRS = parse_trusted_proxy_cidrs(os.getenv("TRUSTED_PROXY_CIDRS"))
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_RESPONSE_CACHE_ENTRY_BYTES = 1024 * 1024
_ORIGIN_TOKEN_HEADER = "x-mapilog-origin-token"
_ORIGIN_CLIENT_IP_HEADERS = frozenset({"cf-connecting-ip", "x-mapilog-client-ip"})


@dataclass(frozen=True, slots=True)
class _CachedAnalysis:
    page: RaceAnalysisPage
    expires_at: float


@dataclass(frozen=True, slots=True)
class _AnalysisKey:
    race_id: int | None
    race_date: date | None
    today: date | None
    history_limit: int = 12
    start: date | None = None
    end: date | None = None
    meet: int | None = None
    distance: int | None = None
    grade: str = ""


_PageCacheKey = tuple[object, ...] | _AnalysisKey


def _enabled_environment_flag(name: str) -> bool:
    value = os.getenv(name, "0").strip()
    if value not in {"0", "1"}:
        raise ValueError(f"{name} must be 0 or 1")
    return value == "1"


def _diagnostic_path(path: str) -> str:
    """Keep logs low-cardinality and omit user supplied identifiers."""
    if path.startswith("/articles/"):
        return "/articles/{slug}"
    if path in {"/", "/schedule", "/analysis", "/m/analysis", "/forecast", "/validation",
                "/api/analysis/export.csv", "/predictions", "/api/predictions",
                "/data-status", "/api/calendar", "/articles", "/robots.txt",
                "/health", "/health/ready"}:
        return path
    match = re.fullmatch(r"/(races|running-trials)/[^/]+", path)
    if match:
        return f"/{match.group(1)}/{{id}}"
    match = re.fullmatch(r"/(horses|jockeys|trainers|owners)(?:/[^/]+)?", path)
    if match:
        base = f"/{match.group(1)}"
        return base if path == base else f"{base}/{{id}}"
    match = re.fullmatch(r"/racecourses/(seoul|jeju|busan|yeongcheon)/distances", path)
    if match:
        return "/racecourses/{meet}/distances"
    match = re.fullmatch(r"/racecourses/(seoul|jeju|busan|yeongcheon)/course", path)
    if match:
        return "/racecourses/{meet}/course"
    if path.startswith("/static/"):
        return "/static/{asset}"
    return "/_other"


def _public_policy_contact() -> tuple[str, str | None]:
    """Return only validated, intentionally public contact details."""
    operator_name = os.getenv("MAPILOG_OPERATOR_NAME", "김용진").strip()
    if (
        not operator_name
        or len(operator_name) > 80
        or any(ord(character) < 32 or ord(character) == 127 for character in operator_name)
    ):
        operator_name = "마필로그 운영자"

    contact_email = os.getenv("MAPILOG_CONTACT_EMAIL", "mapilog999@gmail.com").strip()
    if len(contact_email) > 254 or not _PUBLIC_CONTACT_EMAIL_RE.fullmatch(contact_email):
        return operator_name, None
    return operator_name, contact_email


def _response_bytes(response: Response) -> int | None:
    body = getattr(response, "body", None)
    if isinstance(body, (bytes, bytearray)):
        return len(body)
    length = response.headers.get("content-length")
    return int(length) if length and length.isdecimal() else None


def _client_rate_key(request: Request) -> str:
    return request.state.client_identity.rate_key


def _layout_aware_request(request: Request) -> bool:
    path = request.url.path
    return path in {
        "/", "/schedule", "/analysis", "/articles", "/racing-data", "/guide", "/privacy", "/terms",
        "/racing-guide", "/stories", "/horses", "/jockeys", "/trainers", "/owners",
    } or bool(
        re.fullmatch(
            r"/(?:races|articles|racing-data|racing-guide|stories|horses|jockeys|trainers|owners)"
            r"/[^/]+",
            path,
        )
    )


def _layout_query_value(request: Request) -> str | None:
    values = request.query_params.getlist("layout")
    if len(values) != 1 or values[0] not in _LAYOUT_QUERY_VALUES:
        return None
    return values[0]


def _layout_cookie_cache_safe(request: Request) -> bool:
    """Ignore analytics-only cookies; reject session and unknown cookies.

    These public templates use only hr-layout. Analytics identifiers never
    enter the rendered HTML or its cache key, and are not retained in cache.
    """
    raw_cookie = request.headers.get("cookie", "")
    if not raw_cookie:
        return True
    parts = [part.strip() for part in raw_cookie.split(";") if part.strip()]
    layout_seen = False
    for part in parts:
        name, separator, value = part.partition("=")
        if not separator:
            return False
        if re.fullmatch(r"_ga(?:_[A-Za-z0-9]+)?|_gid|_gat(?:_[A-Za-z0-9_]+)?", name):
            continue
        if (
            name != "hr-layout"
            or layout_seen
            or value not in {"mobile", "desktop"}
            or request.cookies.get("hr-layout") != value
        ):
            return False
        layout_seen = True
    return True


def _is_mobile_request(request: Request) -> bool:
    requested_layout = _layout_query_value(request)
    if requested_layout == "mobile":
        return True
    if requested_layout == "desktop":
        return False

    layout = request.cookies.get("hr-layout")
    if requested_layout != "auto":
        if layout == "mobile":
            return True
        if layout == "desktop":
            return False
    return bool(_MOBILE_UA.search(request.headers.get("user-agent", "")))


def _mobile_race_analysis(request: Request) -> bool:
    params = request.query_params
    return _is_mobile_request(request) and params.get("view") != "full" and not params.get("tab")


def _history_analysis_key(request: Request, today: date) -> _AnalysisKey | None:
    path = request.url.path
    if path.startswith("/races/"):
        return _AnalysisKey(int(path.rsplit("/", 1)[-1].lstrip("0")), None, today)
    params = request.query_params

    def integer(name: str) -> int | None:
        raw = params.get(name)
        if raw is None:
            return None
        if not (raw.isascii() and raw.isdecimal()):
            raise ValueError
        return int(raw)

    def iso_date(name: str) -> date | None:
        raw = params.get(name)
        if raw is None:
            return None
        day = date.fromisoformat(raw)
        if day.isoformat() != raw:
            raise ValueError
        return day

    # FastAPI still validates and resolves the route. Alternate encodings
    # use the ordinary guarded path unless the cache key is unambiguous.
    try:
        race_date = iso_date("date")
        return _AnalysisKey(
            integer("race_id"), race_date, today if race_date is None else None,
            60 if integer("history_limit") == 60 else 12,
            iso_date("start"), iso_date("end"), integer("meet"), integer("distance"),
            params.get("grade", ""),
        )
    except ValueError:
        return None


def _legacy_mobile_target(
    request: Request,
    path: str,
    *,
    exclude: frozenset[str] = frozenset(),
    fragment: str = "",
) -> str:
    query = urlencode(
        [
            (key, value)
            for key, value in request.query_params.multi_items()
            if key not in exclude
        ]
    )
    target = f"{path}?{query}" if query else path
    return f"{target}#{fragment}" if fragment else target


def _permanent_redirect(url: str) -> RedirectResponse:
    return RedirectResponse(
        url=url,
        status_code=301,
        headers={"Cache-Control": "public, max-age=3600"},
    )


def create_app(
    session_factory: Callable[[], Session] | None = None,
    *,
    editorial_reader: EditorialReader | None = None,
    member_beta: MemberBeta | None = None,
) -> FastAPI:
    operator_test = _enabled_environment_flag("MAPILOG_MEMBER_OPERATOR_TEST")
    public_members = _enabled_environment_flag("MAPILOG_MEMBER_ENABLED")
    if operator_test and (public_members or member_beta is not None):
        raise ValueError("Operator testing cannot be combined with public or preview membership")
    production_members = member_beta is None and (public_members or operator_test)
    if session_factory is None:
        session_factory = get_web_session_factory(require_dedicated_reader=production_members)
    app = FastAPI(
        title="한국 경마 데이터 보드",
        description="한국마사회 일정과 결과를 조회하는 로컬 대시보드",
    )
    templates = Jinja2Templates(directory=WEB_ROOT / "templates")
    templates.env.globals["search_metadata"] = search_metadata
    templates.env.globals["structured_data"] = structured_data
    templates.env.globals["youtube_channel"] = YOUTUBE_CHANNEL
    templates.env.globals["article_preoff_status"] = article_preoff_status
    templates.env.globals["article_prose_parts"] = article_prose_parts
    templates.env.globals["article_record_points"] = article_record_points
    data_stories = load_data_stories()
    reader = editorial_reader
    if reader is None:
        reader = configured_reader(session_factory)
    bundled = build_editorial_catalog((), data_stories=data_stories)

    def catalog(*, detail: tuple[str, str] | None = None) -> EditorialCatalog:
        items = reader.catalog(detail=detail) if reader is not None else ()
        return build_editorial_catalog(items, data_stories=data_stories) if items else bundled

    def editorial_detail(
        request: Request, collection: EditorialCatalog, kind: str, slug: str, next_guide=None,
    ) -> HTMLResponse | None:
        card = next(
            (c for c in collection.published if c.kind == kind and c.slug == slug), None,
        )
        if reader is None or card is None:
            return None
        document = reader.document(kind, slug, expected_revision=card.revision)
        if document is None:
            return None
        if layout := document.get("layout"):
            context = layout_context(document)
            if kind == "guide":
                context.update(guide_context(collection), next_guide=next_guide)
            elif kind == "story":
                context["stories"] = collection.stories
            return templates.TemplateResponse(
                request=request,
                name=LAYOUT_TEMPLATES[layout],
                context={
                    **context, "document": document, "mobile_view": _is_mobile_request(request),
                },
                headers={"Cache-Control": "private, no-store", "X-Mapilog-Editorial": "published"},
            )
        section = card.href.split("/", 2)[1]
        sources = document.get("sources", [])
        citation = card.video_url or (sources[0]["url"] if sources else None)
        return templates.TemplateResponse(
            request=request,
            name="editorial/detail.html",
            context={
                "active_nav": "notes" if kind == "note" else section,
                "mobile_view": _is_mobile_request(request),
                "document": document,
                "published_date": card.published_date,
                "next_guide": next_guide,
                "editorial": EditorialPage(
                    document["title"], document["summary"], card.label, "/" + section,
                    modified=card.published_date, citation=citation,
                ),
            },
            headers={"Cache-Control": "private, no-store"},
        )

    primary_paths = (
        *_SITEMAP_PATHS, "/racing-data", *(f"/racing-data/{slug}" for slug in data_stories),
    )
    primary_sitemap = xml_document(list(primary_paths))
    app.mount("/static", StaticFiles(directory=WEB_ROOT / "static"), name="static")
    app.include_router(create_feedback_router(client_key=_client_rate_key))
    app.include_router(create_article_admin_router(templates, session_factory))
    if production_members:
        from horse_racing.web.member_runtime import production_access

        member_beta = production_access(_is_mobile_request, operator_test=operator_test)
    member_origin = getattr(member_beta, "origin", "")
    google_members = bool(member_origin and not getattr(member_beta, "preview", False))
    templates.env.globals["google_members"] = google_members and not operator_test
    templates.env.globals["member_operator_test"] = operator_test
    templates.env.globals["member_local"] = member_origin == "http://127.0.0.1:8766"
    beta_edition = PublicEdition(member_beta.public_articles() if member_beta is not None else [])
    if member_beta is not None:
        member_beta.install(app, templates)

    @app.exception_handler(404)
    async def public_not_found(request: Request, exc: StarletteHTTPException) -> Response:
        parts = request.url.path.strip("/").split("/")
        section = parts[0]
        if request.method not in {"GET", "HEAD"} or section in _NON_PAGE_SECTIONS:
            return await http_exception_handler(request, exc)

        title, message, href, label = _MISSING_DETAILS.get(section, _MISSING_PAGE)
        if kind := ENTITY_KINDS.get(section):
            title = f"요청하신 {kind.label} 정보를 찾을 수 없습니다"
            message = "목록에서 이름으로 다시 검색해 주세요."
            href, label = f"/{section}", f"{kind.label} 목록 보기"
        elif section == "racecourses":
            title = "경마장·거리 정보를 찾을 수 없습니다"
            message = "경마장과 경주 거리를 확인하고 다시 선택해 주세요."
            href, label = "/schedule", "일정·기록 보기"
            if len(parts) > 1 and parts[1] in {"seoul", "jeju", "busan", "yeongcheon"}:
                href, label = f"/racecourses/{parts[1]}/distances", "거리별 기록 보기"

        return templates.TemplateResponse(
            request=request,
            name="public_error.html",
            status_code=404,
            context={
                "active_nav": "error",
                "mobile_view": _is_mobile_request(request),
                "public_error_page": True,
                "error_title": title,
                "error_message": message,
                "recovery_href": href,
                "recovery_label": label,
            },
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
        )

    # Read-only public surface: bounded per-client protection and short-lived caches.
    request_limiter = BoundedRequestLimiter(max_clients=4096, idle_ttl=120.0)
    login_limiter = BoundedRequestLimiter(max_clients=4096, idle_ttl=120.0)
    page_cache: BoundedTTLCache[_PageCacheKey, object] = BoundedTTLCache(
        max_entries=192,
        max_bytes=12 * 1024 * 1024,
        max_entry_bytes=2 * 1024 * 1024,
        size_of=lambda value: bounded_size(value, limit=2 * 1024 * 1024),
    )
    historical_analysis_cache: BoundedTTLCache[_PageCacheKey, object] = BoundedTTLCache(
        max_entries=64,
        max_bytes=4 * 1024 * 1024,
        max_entry_bytes=2 * 1024 * 1024,
        size_of=lambda value: bounded_size(value, limit=2 * 1024 * 1024),
    )
    historical_analysis_ttl = historical_analysis_data_ttl(
        os.getenv("MAPILOG_HISTORICAL_ANALYSIS_DATA_TTL_SECONDS"),
    )
    cache_key_locks: SyncLockRegistry[_PageCacheKey] = SyncLockRegistry()
    calendar_cache: BoundedTTLCache[str, CalendarIndex] = BoundedTTLCache(
        max_entries=1,
        max_bytes=4 * 1024 * 1024,
        max_entry_bytes=4 * 1024 * 1024,
        size_of=lambda value: bounded_size(value, limit=4 * 1024 * 1024),
    )

    def html_cache(entries: int, mib: int):
        return BoundedTTLCache[str, tuple[int, dict[str, str], bytes, float | None]](
            max_entries=entries, max_bytes=mib * 1024 * 1024,
            max_entry_bytes=_MAX_RESPONSE_CACHE_ENTRY_BYTES,
            size_of=lambda value: len(value[2]),
        )

    # Keep the existing combined 32 MiB / 512-entry ceiling. Avoid both
    # eviction and lock contention between a historical sweep and live pages.
    public_responses = html_cache(384, 24)
    history_responses = html_cache(128, 8)
    history_guard = HistoryGuard(enabled=not _enabled_environment_flag(
        "MAPILOG_DISABLE_HISTORY_LIMIT"
    ))
    history_locks: AsyncLockRegistry[str] = AsyncLockRegistry(
        stripes=128, max_waiters=128, wait_timeout=HistoryGuard.VARIANT_WAIT_SECONDS,
    )
    response_locks: AsyncLockRegistry[str] = AsyncLockRegistry()
    request_policy = RequestPolicy()
    active_request_gate = ActiveRequestGate(limit=16)
    policy_log_lock = Lock()
    policy_log_state: dict[tuple[str, str], tuple[float, int]] = {}

    def policy_log_suppressed(category: str, reason: str) -> int | None:
        key = (category, reason)
        now = monotonic()
        with policy_log_lock:
            last_log, suppressed = policy_log_state.get(key, (now - 60.0, 0))
            if now - last_log < 60.0:
                policy_log_state[key] = (last_log, suppressed + 1)
                return None
            policy_log_state[key] = (now, 0)
            return suppressed

    # PostgreSQL's configured pool is three connections per instance. Queue a
    # bounded number of cache-miss reads behind those slots rather than
    # rejecting a shared-NAT burst or letting every worker hit the pool.
    database_admission = BoundedAsyncGate(limit=3, max_waiters=192)
    # Static assets are cheap and required by every cold browser; keep their
    # response buffering bounded while allowing a normal 100-client burst.
    response_admission = BoundedAsyncGate(limit=16, max_waiters=2048)
    denial_sampler = BoundedEventSampler(max_keys=32, events_per_window=10)
    observe_client_ip = _enabled_environment_flag("MAPILOG_CLIENT_IP_DIAGNOSTICS")
    origin_token = os.getenv("MAPILOG_ORIGIN_TOKEN", "")
    if origin_token and len(origin_token) < 32:
        raise ValueError("MAPILOG_ORIGIN_TOKEN must be at least 32 characters")
    require_origin_token = _enabled_environment_flag("MAPILOG_REQUIRE_ORIGIN_TOKEN")
    if require_origin_token and not origin_token:
        raise ValueError(
            "MAPILOG_ORIGIN_TOKEN must be set to at least 32 characters when "
            "MAPILOG_REQUIRE_ORIGIN_TOKEN=1"
        )
    origin_client_ip_header = os.getenv(
        "MAPILOG_CLIENT_IP_HEADER", "cf-connecting-ip"
    ).strip().lower()
    if origin_client_ip_header not in _ORIGIN_CLIENT_IP_HEADERS:
        raise ValueError(
            "MAPILOG_CLIENT_IP_HEADER must be cf-connecting-ip or x-mapilog-client-ip"
        )
    origin_https = _enabled_environment_flag("MAPILOG_ORIGIN_HTTPS")
    if origin_https and not origin_token:
        raise ValueError("MAPILOG_ORIGIN_HTTPS=1 requires MAPILOG_ORIGIN_TOKEN")

    def cached(
        key: tuple[object, ...],
        loader: Callable[[], T],
        ttl: float = 20.0,
        *,
        cache: BoundedTTLCache[_PageCacheKey, object] | None = None,
    ) -> T:
        target = page_cache if cache is None else cache
        now = monotonic()
        cached_value = target.get(key, now=now)
        if cached_value is not None:
            return cached_value  # type: ignore[return-value]
        with cache_key_locks.hold(key):
            cached_value = target.get(key, now=monotonic())
            if cached_value is not None:
                return cached_value  # type: ignore[return-value]
            value = loader()
            target.set(key, value, ttl=ttl)
            return value

    def cached_analysis(key: _AnalysisKey, *, today: date) -> _CachedAnalysis | None:
        now = monotonic()
        if (
            key.race_date is not None and is_historical_race_date(key.race_date, today=today)
            or key.race_date is None and key.race_id is not None
        ):
            historical = historical_analysis_cache.get(key, now=now)
            if isinstance(historical, _CachedAnalysis):
                return historical
        live = page_cache.get(key, now=now)
        return live if isinstance(live, _CachedAnalysis) else None

    def calendar_index_data() -> CalendarIndex:
        index = calendar_cache.get("dates")
        if index is not None:
            return index
        with cache_key_locks.hold(("dashboard-calendar",)):
            index = calendar_cache.get("dates")
            if index is not None:
                return index
            with session_factory() as session:
                index = load_calendar_index(session)
            calendar_cache.set("dates", index, ttl=300.0)
            return index

    @app.middleware("http")
    async def public_safety(request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.scope.get("path", "")
        if path != "/member" and not path.startswith("/member/"):
            return await apply_public_safety(request, call_next, path, private_member=False)

        request.state.member_nonce = secrets.token_urlsafe(24)
        try:
            response = await apply_public_safety(request, call_next, path, private_member=True)
        except Exception:
            # Raw exceptions can carry credentials or manuscript data. Keep them out of server logs.
            print(json.dumps({
                "event": "member_request_failed", "severity": "ERROR", "status_code": 500,
            }, separators=(",", ":")), flush=True)
            response = PlainTextResponse(
                "회원 요청을 처리할 수 없습니다. 잠시 후 다시 시도해 주세요.", status_code=500,
            )
        response.headers.update({
            "Cache-Control": "private, no-store",
            "X-Robots-Tag": "noindex, nofollow",
            "Referrer-Policy": "no-referrer" if path == "/member/auth/callback" else "same-origin",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'self'; base-uri 'none'; object-src 'none'; "
                "form-action 'self' https://accounts.google.com; frame-ancestors 'none'; "
                "style-src 'self' 'unsafe-inline'; "
                f"script-src 'self' 'nonce-{request.state.member_nonce}'"
            ),
        })
        return response

    async def apply_public_safety(  # type: ignore[no-untyped-def]
        request: Request, call_next, path: str, *, private_member: bool,
    ) -> Response:
        started_at = monotonic()

        def identity_diagnostics() -> dict:
            if not observe_client_ip or not hasattr(request.state, "client_identity"):
                return {}
            return request.state.client_identity.diagnostics()

        def finish(response: Response) -> Response:
            if request.url.path == "/admin" or request.url.path.startswith("/admin/"):
                response.headers["Cache-Control"] = "private, no-store"
                response.headers["X-Robots-Tag"] = "noindex, nofollow"
                response.headers["Referrer-Policy"] = (
                    "no-referrer" if request.url.path == "/admin/auth/callback" else "same-origin"
                )
                response.headers["Content-Security-Policy"] = (
                    "default-src 'self'; base-uri 'none'; object-src 'none'; "
                    "form-action 'self' https:; frame-ancestors 'none'"
                )
            layout_choice = (
                _layout_query_value(request) if _layout_aware_request(request) else None
            )
            has_layout_cookie = (
                _layout_aware_request(request) and "hr-layout" in request.cookies
            )
            if (
                has_layout_cookie
                or layout_choice is not None
                or request.url.path in {"/guide", "/privacy", "/terms", "/racing-guide", "/stories"}
                or request.url.path.startswith(("/racing-guide/", "/stories/"))
            ):
                response.headers["Cache-Control"] = "private, no-store"
                vary = [
                    value.strip()
                    for value in response.headers.get("Vary", "").split(",")
                    if value.strip()
                ]
                if not any(value.lower() == "cookie" for value in vary):
                    vary.append("Cookie")
                response.headers["Vary"] = ", ".join(vary)
                if layout_choice is not None and response.status_code < 400:
                    secure_cookie = request.url.scheme == "https"
                    if layout_choice == "auto":
                        response.delete_cookie(
                            "hr-layout", path="/", secure=secure_cookie,
                            httponly=True, samesite="lax",
                        )
                    else:
                        response.set_cookie(
                            "hr-layout", layout_choice, max_age=31_536_000, path="/",
                            secure=secure_cookie, httponly=True, samesite="lax",
                        )
            policy = getattr(response, "policy_diagnostics", None)
            status = response.status_code
            if policy is not None or status in {413, 429}:
                policy = policy or {
                    "category": "protection_policy",
                    "reason": "response_limit" if status == 413 else "unclassified_rate_limit",
                    "count": None,
                    "limit": None,
                }
                event = {
                    "event": "request_policy_denied",
                    **identity_diagnostics(),
                    "severity": "WARNING",
                    "status_code": status,
                    "category": policy.get("category"),
                    "reason": policy.get("reason"),
                    "path": _diagnostic_path(request.scope.get("path", "")),
                    "count": policy.get("count"),
                    "limit": policy.get("limit"),
                    "retry_after": response.headers.get("retry-after"),
                    "duration_ms": round((monotonic() - started_at) * 1000, 2),
                    "response_bytes": _response_bytes(response),
                }
                suppressed = policy_log_suppressed(
                    str(policy.get("category")), str(policy.get("reason"))
                )
                if suppressed is not None:
                    if suppressed:
                        event["suppressed_count"] = suppressed
                    print(json.dumps(event, separators=(",", ":")), flush=True)
            elif status < 400 and random.random() < 0.01:
                event = {
                    "event": "request_sample",
                    **identity_diagnostics(),
                    "severity": "INFO",
                    "status_code": status,
                    "path": _diagnostic_path(request.scope.get("path", "")),
                    "duration_ms": round((monotonic() - started_at) * 1000, 2),
                    "response_bytes": _response_bytes(response),
                    "cache_status": response.headers.get("X-Mapilog-Cache", "BYPASS"),
                }
                should_log, _ = denial_sampler.should_log("request_sample", now=monotonic())
                if should_log:
                    print(json.dumps(event, separators=(",", ":")), flush=True)
            return response

        token_values = request.headers.getlist(_ORIGIN_TOKEN_HEADER)
        token_matches = not origin_token or (
            len(token_values) == 1
            and hmac.compare_digest(
                token_values[0].encode("utf-8"), origin_token.encode("utf-8")
            )
        )
        peer = request.client.host if request.client else None
        identity = resolve_client_identity(
            peer, request.headers.getlist("x-forwarded-for"), _TRUSTED_PROXY_CIDRS,
            origin_ip_values=request.headers.getlist(origin_client_ip_header),
            origin_authenticated=bool(origin_token and token_matches),
        )
        if not token_matches or (origin_token and identity.source != "authenticated_origin"):
            denied = Response(status_code=403, headers={"Cache-Control": "no-store"})
            denied.policy_diagnostics = {  # type: ignore[attr-defined]
                "category": "origin_guard",
                "reason": "missing_or_invalid_token",
                "count": None,
                "limit": None,
            }
            return finish(denied)
        request.state.client_identity = identity
        user_agent = request.headers.get("user-agent", "")
        blocked_reason = "bulk_harvester" if is_bulk_crawler(user_agent) else None
        if path != "/robots.txt" and blocked_reason is not None:
            denied = Response(
                status_code=403,
                headers={
                    "Cache-Control": "no-store",
                    "X-Robots-Tag": "noindex, nofollow",
                },
            )
            denied.policy_diagnostics = {  # type: ignore[attr-defined]
                "category": "user_agent_block",
                "reason": blocked_reason,
                "count": None,
                "limit": None,
            }
            return finish(denied)

        probe_reason = scanner_probe_reason(path)
        if path == "/" and "rest_route" in request.query_params:
            probe_reason = "wordpress_route"
        if probe_reason is not None:
            # Before rate-key allocation, cache locks, rendering or DB admission.
            # No search-bot exemption: a spoofed User-Agent must not bypass this.
            denied = Response(status_code=404, headers={
                "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                "X-Content-Type-Options": "nosniff",
            })
            denied.policy_diagnostics = {  # type: ignore[attr-defined]
                "category": "scanner_probe",
                "reason": probe_reason,
                "count": None,
                "limit": None,
            }
            return finish(denied)

        if origin_https:
            # This mode is reached only after the configured origin token and
            # client IP have both been validated above. The LB frontend is TLS.
            request.scope["scheme"] = "https"
        else:
            trusted_scheme = trusted_forwarded_scheme(
                peer, request.headers.get("x-forwarded-proto"), _TRUSTED_PROXY_CIDRS
            )
            if trusted_scheme:
                request.scope["scheme"] = trusted_scheme
            elif request.headers.get("host", "").lower().split(":", 1)[0] in {
                "mapilog.xyz", "www.mapilog.xyz"
            }:
                # The production host is HTTPS-only. This keeps url_for output
                # correct behind TLS termination without trusting arbitrary XFP.
                request.scope["scheme"] = "https"

        # Import URL helpers only after applying a proxy scheme from a trusted peer.
        path = request.url.path
        if private_member and google_members:
            if (
                request.headers.getlist("host") != [member_origin.split("://")[1]]
                or request.scope["scheme"] != member_origin.split("://")[0]
            ):
                return finish(Response(status_code=400))
            if path.startswith("/member/auth/") and not login_limiter.allow(
                _client_rate_key(request), now=monotonic(), window_seconds=60, window_limit=60,
                burst_seconds=5, burst_limit=16,
            ):
                return finish(Response(status_code=429, headers={"Retry-After": "60"}))

        if path != "/health":
            client = _client_rate_key(request)
            crawler_request = bool(_CRAWLER_UA.search(user_agent))
            window_limit = (
                _CRAWLER_REQUESTS_PER_WINDOW
                if crawler_request
                else _HUMAN_REQUESTS_PER_WINDOW
            )
            burst_limit = (
                _CRAWLER_REQUESTS_PER_BURST
                if crawler_request
                else _HUMAN_REQUESTS_PER_BURST
            )
            now = monotonic()
            allowed, rate_diagnostics = request_limiter.allow_with_diagnostics(
                client,
                now=now,
                window_seconds=_RATE_LIMIT_WINDOW_SECONDS,
                window_limit=window_limit,
                burst_seconds=_RATE_LIMIT_BURST_SECONDS,
                burst_limit=burst_limit,
                strict_sliding_window=crawler_request,
            )
            if not allowed:
                denied = PlainTextResponse(
                    "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
                    status_code=429,
                    headers={"Retry-After": "60", "Cache-Control": "no-store"},
                )
                denied.policy_diagnostics = rate_diagnostics  # type: ignore[attr-defined]
                return finish(denied)

        if request.method in {"GET", "HEAD"}:
            client = _client_rate_key(request)
            policy_response = request_policy.check_request(
                request, client_key=client, now=monotonic()
            )
            if policy_response is not None:
                return finish(policy_response)

        if request.url.hostname == "www.mapilog.xyz":
            canonical_url = request.url.replace(scheme="https", netloc="mapilog.xyz")
            return finish(RedirectResponse(
                url=str(canonical_url),
                status_code=301,
                headers={"Cache-Control": "public, max-age=3600"},
            ))

        cacheable = request.method == "GET" and (
            path in {"/", "/schedule", "/m", "/analysis", "/m/analysis", "/articles"}
            or path == "/api/calendar"
            or path.startswith("/races/")
            or path == "/sitemap-index.xml"
            or (path.startswith("/sitemaps/") and path != "/sitemaps/articles.xml")
            or bool(re.fullmatch(r"/(horses|jockeys|trainers|owners)(?:/[^/]+)?", path))
        )
        view_bit = "m" if _is_mobile_request(request) or request.url.path.startswith("/m") else "d"
        # Template responses contain absolute URLs generated from the request
        # origin. Keep caches isolated per origin so the apex, www, and
        # run.app hosts never receive HTML rendered for another host, while
        # mobile and desktop variants remain separate within the same host.
        normalized_query = normalized_query_key(request)
        response_key = (
            f"{request.url.scheme}://{request.url.netloc}"
            f"|{'shared' if path == '/api/calendar' else view_bit}:{path}?{normalized_query}"
        )
        if path == "/analysis":
            fragment = view_bit == "d" and request.headers.get("x-analysis-fragment") == "workspace"
            response_key += "|workspace" if fragment else "|document"
        request_cache_safe = (
            not request.headers.get("authorization")
            and _layout_cookie_cache_safe(request)
            and (path != "/api/calendar" or not request.headers.get("cookie"))
            # Analysis links and forms preserve these user-specific filters
            # even though the underlying race data cache ignores them.
            and (
                path != "/analysis"
                or not {"q", "horse", "jockey_id"}.intersection(request.query_params)
            )
        )
        cacheable = cacheable and request_cache_safe
        historical = False
        history_key = None
        if request.method in {"GET", "HEAD"}:
            history_params = None
            if path in {"/analysis", "/api/analysis/export.csv"}:
                history_params = request.query_params
            elif re.fullmatch(r"/races/[0-9]+", path) and _mobile_race_analysis(request):
                # The compact mobile card also calls the full analysis loader.
                history_params = {"race_id": path.rsplit("/", 1)[-1]}
            if history_params is not None:
                today = today_seoul()
                historical = history_guard.needs_limit(history_params, today=today)
                if historical and history_guard.enabled:
                    history_key = _history_analysis_key(request, today)
                    request.state.analysis_request_day = today
        response_cache = history_responses if historical else public_responses
        locks = history_locks if historical and history_guard.enabled else response_locks

        def analysis_cache_header(deadline: float | None) -> str:
            seconds = 20 if deadline is None else min(20, max(0, int(deadline - monotonic())))
            return f"private, max-age={seconds}"

        def hit() -> Response | None:
            value = response_cache.get(response_key)
            if value is None and historical and (
                path.startswith("/races/") or "date" not in request.query_params
            ):
                # Another request may have resolved this ID while we waited.
                value = public_responses.get(response_key)
            if value is None:
                return None
            status, headers, body, deadline = value
            result = Response(
                content=body, status_code=status, headers={**headers, "X-Mapilog-Cache": "HIT"},
            )
            if deadline is not None and path == "/analysis":
                result.headers["Cache-Control"] = analysis_cache_header(deadline)
            return result

        if cacheable and (existing := hit()) is not None:
            return finish(existing)

        async def build_response():  # type: ignore[no-untyped-def]
            try:
                response = await call_next(request)
            except SQLAlchemyError as exc:
                if private_member:
                    return PlainTextResponse(
                        "회원 정보를 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.",
                        status_code=503, headers={"Retry-After": "5"},
                    )
                if not isinstance(exc, DBAPIError):
                    raise
                sqlstate = getattr(exc.orig, "sqlstate", None)
                if sqlstate not in {"57014", "55P03"}:
                    raise
                # Do not expose SQL, bind parameters or connection details.
                # The route's session context has already rolled back here.
                denied = JSONResponse(
                    {"detail": "조회 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."},
                    status_code=503,
                    headers={
                        "Cache-Control": "no-store", "Retry-After": "3",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
                denied.policy_diagnostics = {  # type: ignore[attr-defined]
                    "category": "database",
                    "reason": "statement_timeout" if sqlstate == "57014" else "lock_timeout",
                    "count": None,
                    "limit": None,
                }
                return denied
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            if (
                (path.startswith("/static/") or path == "/favicon.ico")
                and response.status_code < 400
            ):
                # Web fonts and stylesheets carry the package version in their path.
                cache_policy = (
                    "public, max-age=31536000, immutable"
                    if path.startswith("/static/fonts/") and path.endswith((".woff2", ".css"))
                    else "public, max-age=3600"
                )
                response.headers.setdefault("Cache-Control", cache_policy)
            if _layout_aware_request(request):
                vary = [
                    value.strip()
                    for value in response.headers.get("Vary", "").split(",")
                    if value.strip()
                ]
                if not any(value.lower() == "user-agent" for value in vary):
                    vary.append("User-Agent")
                if path == "/analysis" and view_bit == "d" and not any(
                    value.lower() == "x-analysis-fragment" for value in vary
                ):
                    vary.append("X-Analysis-Fragment")
                response.headers["Vary"] = ", ".join(vary)
            deadline = getattr(request.state, "response_cache_expires_at", None)
            if response.status_code == 200 and path in {"/analysis", "/m/analysis"}:
                response.headers["Cache-Control"] = analysis_cache_header(deadline)
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'unsafe-inline' "
                "https://www.googletagmanager.com; "
                "style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; "
                "img-src 'self' data: https://www.googletagmanager.com "
                "https://*.google-analytics.com; "
                "connect-src 'self' https://www.googletagmanager.com "
                "https://*.google-analytics.com https://*.google.com; "
                "frame-src 'self' https://www.googletagmanager.com; "
                "frame-ancestors 'none'"
            )
            content_length = response.headers.get("content-length")
            if (
                content_length
                and content_length.isdecimal()
                and int(content_length) > _MAX_RESPONSE_BYTES
            ):
                iterator = response.body_iterator
                close = getattr(iterator, "aclose", None)
                if close is not None:
                    await close()
                denied = PlainTextResponse(
                    "응답이 허용된 크기를 초과했습니다.",
                    status_code=413,
                    headers={"Cache-Control": "no-store"},
                    background=response.background,
                )
                denied.policy_diagnostics = {  # type: ignore[attr-defined]
                    "category": "response_size",
                    "reason": "content_length_limit",
                    "count": int(content_length),
                    "limit": _MAX_RESPONSE_BYTES,
                }
                return denied
            body_buffer = bytearray()
            iterator = response.body_iterator
            async for chunk in iterator:
                if len(body_buffer) + len(chunk) > _MAX_RESPONSE_BYTES:
                    close = getattr(iterator, "aclose", None)
                    if close is not None:
                        await close()
                    denied = PlainTextResponse(
                        "응답이 허용된 크기를 초과했습니다.",
                        status_code=413,
                        headers={"Cache-Control": "no-store"},
                        background=response.background,
                    )
                    denied.policy_diagnostics = {  # type: ignore[attr-defined]
                        "category": "response_size",
                        "reason": "stream_body_limit",
                        "count": len(body_buffer) + len(chunk),
                        "limit": _MAX_RESPONSE_BYTES,
                    }
                    return denied
                body_buffer.extend(chunk)
            body = bytes(body_buffer)
            if (
                cacheable
                and response.status_code == 200
                and len(body) <= _MAX_RESPONSE_CACHE_ENTRY_BYTES
                and "set-cookie" not in response.headers
            ):
                headers = dict(response.headers)
                cache_value = (response.status_code, headers, body, deadline)
                ttl = getattr(request.state, "response_cache_ttl", response_cache_ttl(path))
                if reader is not None and (
                    path in {"/", "/articles"} or path.startswith("/horses/")
                ):
                    ttl = min(ttl, 20.0)
                now = monotonic()
                if deadline is not None:
                    ttl = min(ttl, deadline - now)
                if ttl > 0:
                    # A cold ID-only link may have resolved to a live race.
                    target = response_cache
                    actual_day = getattr(request.state, "analysis_race_date", None)
                    if historical and actual_day and not is_historical_race_date(
                        actual_day, today=today_seoul(),
                    ):
                        target = public_responses
                    target.set(response_key, cache_value, ttl=ttl, now=now)
                headers["X-Mapilog-Cache"] = "MISS"
                response = Response(content=body, status_code=response.status_code, headers=headers)
            else:
                raw_headers = [
                    (name, value)
                    for name, value in response.raw_headers
                    if name.lower() != b"content-length"
                ]
                raw_headers.append((b"content-length", str(len(body)).encode("latin-1")))
                buffered_response = Response(
                    content=body,
                    status_code=response.status_code,
                    headers={},
                    background=response.background,
                )
                buffered_response.raw_headers = raw_headers
                response = buffered_response
            return response

        def concurrency_denial(*, reason: str, count: int, limit: int) -> Response:
            denied = PlainTextResponse(
                "서버가 바쁩니다. 잠시 후 다시 시도해 주세요.",
                status_code=503,
                headers={"Retry-After": "1", "Cache-Control": "no-store"},
            )
            denied.policy_diagnostics = {  # type: ignore[attr-defined]
                "category": "concurrency",
                "reason": reason,
                "count": count,
                "limit": limit,
            }
            return denied

        editorial_read = reader is not None and (
            path == "/sitemap.xml"
            or path.strip("/").split("/", 1)[0] in {"stories", "racing-guide", "racing-data"}
        )
        database_backed = (
            request.method in {"GET", "HEAD"}
            and (editorial_read or request_policy.is_database_backed(path))
        ) or path == "/health/ready"
        asset_request = path.startswith("/static/") or path in {
            "/favicon.ico", "/sitemap.xml",
        }
        queued_request = path != "/health" and (
            database_backed or asset_request or path != "/robots.txt"
        )

        async def admitted_response():  # type: ignore[no-untyped-def]
            if path == "/health":
                return await build_response()
            # A cacheable response is single-flighted before reaching this
            # admission path, so same-key waiters never occupy request/DB slots.
            if queued_request:
                if not await response_admission.acquire():
                    return concurrency_denial(
                        reason="response_queue_full",
                        count=response_admission.waiting_count,
                        limit=response_admission.max_waiters,
                    )
                try:
                    if database_backed:
                        if not await database_admission.acquire():
                            return concurrency_denial(
                                reason="database_queue_full",
                                count=database_admission.waiting_count,
                                limit=database_admission.max_waiters,
                            )
                        try:
                            return await build_response()
                        finally:
                            await asyncio.shield(database_admission.release())
                    return await build_response()
                finally:
                    await asyncio.shield(response_admission.release())

            # Keep the immediate emergency cap for the small diagnostics and
            # crawler endpoints that are outside the read-page admission path.
            if not active_request_gate.try_enter():
                return concurrency_denial(
                    reason="active_request_limit",
                    count=active_request_gate.active_count,
                    limit=active_request_gate.limit,
                )
            try:
                return await build_response()
            finally:
                active_request_gate.leave()

        def rejected_history(denial: Response) -> Response:
            if path == "/analysis":
                request_policy.release_rejected_analysis(_client_rate_key(request))
            return denial

        def cold_history_read() -> bool:
            if history_key is None or not cacheable:
                return True
            analysis = cached_analysis(history_key, today=request.state.analysis_request_day)
            if analysis is None:
                return True
            # Pass the same entry on to the route. A concurrent cache eviction
            # after admission cannot turn this warm render into a cold DB read.
            request.state.warm_analysis = (history_key, analysis)
            return False

        async def admitted_history() -> Response:
            async with history_guard.admit(charge=cold_history_read) as denial:
                if denial is not None:
                    return rejected_history(denial)
                return await admitted_response()

        async def serve_miss() -> Response:
            if not historical or not history_guard.enabled:
                return await admitted_response()
            if history_key is None:
                return await admitted_history()
            # The HTML cache varies by layout and tab. Serialize the underlying
            # analysis query here before reserving any DB or response slots.
            async with history_guard.order_variants(history_key) as denial:
                if denial is not None:
                    return rejected_history(denial)
                return await admitted_history()

        if cacheable:
            try:
                async with locks.hold(response_key):
                    if (existing := hit()) is not None:
                        return finish(existing)
                    return finish(await serve_miss())
            except AsyncLockCapacityExceeded:
                if historical and history_guard.enabled:
                    return finish(rejected_history(history_guard.denial("history_lock")))
                return finish(concurrency_denial(
                    reason="singleflight_capacity_or_timeout",
                    count=locks.outstanding_count,
                    limit=locks.max_waiters,
                ))
        return finish(await serve_miss())

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def readiness() -> dict[str, str]:
        try:
            with session_factory() as session:
                session.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc
        return {"status": "ready"}

    @app.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
    def robots_txt() -> PlainTextResponse:
        return PlainTextResponse(
            "".join(f"User-agent: {name}\nDisallow: /\n\n" for name in BLOCKED_BULK_CRAWLERS)
            + "User-agent: Claude-User\nAllow: /\n\n"
            "User-agent: *\nAllow: /\n\n"
            f"Sitemap: {PUBLIC_SITE_ORIGIN}/sitemap.xml\n"
            f"Sitemap: {PUBLIC_SITE_ORIGIN}/sitemap-index.xml\n",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap_xml() -> Response:
        if reader is None:
            return sitemap_response(primary_sitemap)
        paths = dict.fromkeys([*primary_paths, *(item.href for item in catalog().published)])
        return sitemap_response(xml_document(list(paths)), max_age=20)

    def sitemap_response(body: bytes, *, max_age: int = 3600) -> Response:
        return Response(
            content=body, media_type="application/xml",
            headers={"Cache-Control": f"public, max-age={max_age}"},
        )

    @app.get("/sitemap-index.xml", include_in_schema=False)
    def sitemap_index() -> Response:
        def load():
            with session_factory() as session:
                return load_sitemap_index(session)
        return sitemap_response(cached(("sitemap-index",), load, ttl=3600.0))

    @app.get("/sitemaps/distances.xml", include_in_schema=False)
    def distance_sitemap() -> Response:
        def load():
            with session_factory() as session:
                return load_distance_sitemap(session)
        return sitemap_response(cached(("sitemap-distances",), load, ttl=3600.0))

    @app.get("/sitemaps/articles.xml", include_in_schema=False)
    def article_sitemap() -> Response:
        def load() -> bytes:
            with session_factory() as session:
                return load_article_sitemap(session)

        return sitemap_response(cached(("sitemap-articles",), load, ttl=60.0), max_age=60)

    @app.get("/sitemaps/{kind}/{partition}.xml", include_in_schema=False)
    def detail_sitemap(
        kind: str, partition: Annotated[int, PathParameter(ge=0, le=MAX_PARTITION)],
    ) -> Response:
        if kind not in DETAIL_MODELS:
            raise HTTPException(status_code=404, detail="지원하지 않는 사이트맵입니다.")

        def load():
            with session_factory() as session:
                return load_detail_sitemap(session, kind, partition)
        return sitemap_response(cached(("sitemap", kind, partition), load, ttl=3600.0))

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon_ico() -> FileResponse:
        return FileResponse(
            WEB_ROOT / "static/images/brand/mapilog-favicon.ico",
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/guide", response_class=HTMLResponse)
    def public_guide(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="public_info.html",
            context={"info_page": "guide", "mobile_view": _is_mobile_request(request)},
        )

    def guide_context(collection: EditorialCatalog) -> dict:
        return {
            "active_nav": "racing-guide",
            "guides": collection.guides,
            "featured_data_story": collection.featured_data_story,
        }

    @app.get("/racing-guide", response_class=HTMLResponse)
    def racing_guide_index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="racing_guide/index.html",
            context={**guide_context(catalog()), "mobile_view": _is_mobile_request(request)},
        )

    @app.get("/racing-guide/{number}", response_class=HTMLResponse)
    def racing_guide_lesson(request: Request, number: str) -> HTMLResponse:
        collection = catalog(detail=("guide", number))
        guide_index = next(
            (index for index, guide in enumerate(collection.guides) if guide.slug == number),
            None,
        )
        if guide_index is None:
            raise HTTPException(status_code=404, detail="경마 길라잡이 글을 찾을 수 없습니다.")
        next_guide = next(iter(collection.guides[guide_index + 1:]), None)
        response = editorial_detail(request, collection, "guide", number, next_guide)
        if response is not None:
            return response
        guide = next((g for g in RACING_GUIDES if str(g.number) == number), None)
        if guide is None:
            raise HTTPException(status_code=404, detail="경마 길라잡이 글을 찾을 수 없습니다.")
        # The four published lessons use the same Busan debut. Keep the reference
        # static so a guide view never opens a race or calendar DB session.
        record_path = "/races/26962" if guide.number in (2, 3, 4, 5) else None
        return templates.TemplateResponse(
            request=request,
            name="racing_guide/lesson.html",
            context={
                **guide_context(collection),
                "mobile_view": _is_mobile_request(request),
                "guide": guide,
                "record_path": record_path,
                "editorial": EditorialPage(
                    guide.title, guide.text, "경마 길라잡이", "/racing-guide",
                    citation=PUBLIC_SITE_ORIGIN + record_path if record_path else None,
                ),
                "next_guide": next_guide,
            },
        )

    @app.get("/stories", response_class=HTMLResponse)
    def horse_stories_index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="stories/index.html",
            context={
                "active_nav": "stories", "stories": catalog().stories,
                "mobile_view": _is_mobile_request(request),
            },
        )

    @app.get("/stories/{slug}", response_class=HTMLResponse)
    def horse_story_detail(request: Request, slug: str) -> HTMLResponse:
        collection = catalog(detail=("story", slug))
        response = editorial_detail(request, collection, "story", slug)
        if response is not None:
            return response
        story = next((item for item in HORSE_STORIES if item.slug == slug), None)
        if story is None:
            raise HTTPException(status_code=404, detail="마필 이야기를 찾을 수 없습니다.")
        return templates.TemplateResponse(
            request=request,
            name="stories/detail.html",
            context={
                "active_nav": "stories", "stories": collection.stories,
                "editorial": EditorialPage(
                    story.title, story.summary, "마필 이야기", "/stories",
                    citation=story.video_url,
                ),
                "mobile_view": _is_mobile_request(request),
                "story": story,
            },
        )

    @app.get("/articles", response_class=HTMLResponse)
    def race_articles(request: Request) -> HTMLResponse:
        with session_factory() as session:
            articles = load_article_summaries(session, include_picks=True)
        articles = beta_edition.listing(articles)
        today = today_seoul()
        friday = today + timedelta(days=4 - today.weekday())
        weekdays = (
            ("금요일", ("부산", "제주")),
            ("토요일", ("서울", "제주")),
            ("일요일", ("서울", "영천")),
        )
        weekend = [
            {"day": friday + timedelta(days=offset), "label": label, "venues": venues}
            for offset, (label, venues) in enumerate(weekdays)
        ]
        by_day: dict[str, list[dict]] = {}
        for item in articles:
            if item["date"]:
                by_day.setdefault(item["date"], []).append(item)
        article_dates = set(by_day)
        for tab in weekend:
            published = by_day.get(tab["day"].isoformat())
            if published:
                tab["venues"] = tuple(dict.fromkeys(item["venue"] for item in published))
        weekend_dates = [tab["day"].isoformat() for tab in weekend]
        published_weekend = [day for day in weekend_dates if day in article_dates]
        published_to_date = [day for day in published_weekend if day <= today.isoformat()]
        if published_to_date:
            default_day = published_to_date[-1]
        elif published_weekend:
            default_day = published_weekend[0]
        else:
            default_day = max(today, friday).isoformat()
        # Show the most recent available edition until this weekend has a published race.
        initial_day = default_day if published_weekend else max(article_dates, default=default_day)
        edition = by_day.get(initial_day, [])
        lead = next((item for item in edition if item["video"]), edition[0] if edition else None)
        return templates.TemplateResponse(
            request=request,
            name="race_articles/index.html",
            context={
                "active_nav": "articles",
                "mobile_view": _is_mobile_request(request),
                "by_day": by_day,
                "lead": lead,
                "initial_day": initial_day,
                "data_stories": catalog().data_stories,
                "venues": sorted({item["venue"] for item in articles}),
                "weekend": weekend,
                "article_days": sorted(article_dates.union(weekend_dates), reverse=True),
                "archive_days": sorted(day for day in article_dates if day < friday.isoformat()),
                "default_day": default_day,
            },
            headers={"Cache-Control": "private, no-cache"},
        )

    @app.get("/articles/{slug}", response_class=HTMLResponse)
    def race_article(request: Request, slug: str) -> HTMLResponse:
        if not is_article_slug(slug):
            raise HTTPException(status_code=404, detail="분석글을 찾을 수 없습니다.")
        if slug in beta_edition.documents:
            article, connections = beta_edition.detail(slug)
            return templates.TemplateResponse(
                request=request,
                name="race_articles/detail.html",
                context={
                    "active_nav": "articles",
                    "mobile_view": _is_mobile_request(request),
                    "article": article,
                    "connections": connections,
                    "beta_map": build_racecourse_map(
                        meet_code=3, distance_m=article["beta"]["race"]["distance_m"],
                    ),
                    "editorial": EditorialPage(
                        article["title"], article["description"], "분석글", "/articles",
                    ),
                },
                headers={"Cache-Control": "private, no-cache", "X-Robots-Tag": "noindex"},
            )
        with session_factory() as session:
            article = load_published_article(session, slug)
            if article is None:
                raise HTTPException(status_code=404, detail="분석글을 찾을 수 없습니다.")
            connections = load_article_connections(session, article, slug)
        return templates.TemplateResponse(
            request=request,
            name="race_articles/detail.html",
            context={
                "active_nav": "articles",
                "mobile_view": _is_mobile_request(request),
                "article": article,
                "connections": connections,
                "editorial": EditorialPage(
                    article["title"], article["description"], "분석글", "/articles",
                    author=article["author"],
                    published=article["published_at"].isoformat(timespec="seconds"),
                    modified=article["updated_at"].isoformat(timespec="seconds"),
                ),
            },
            headers={"Cache-Control": "private, no-cache"},
        )

    @app.get("/api/articles/{slug}/runners", include_in_schema=False)
    def article_runner_card(slug: str) -> JSONResponse:
        if not is_article_slug(slug):
            raise HTTPException(status_code=404, detail="분석글을 찾을 수 없습니다.")
        with session_factory() as session:
            runners = load_published_article_runner_card(session, slug)
        if runners is None:
            raise HTTPException(status_code=404, detail="분석글을 찾을 수 없습니다.")
        return JSONResponse(
            runners, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
        )

    @app.get("/racing-data", response_class=HTMLResponse)
    def racing_data_index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="racing_data/index.html",
            context={
                "mobile_view": _is_mobile_request(request), "data_stories": catalog().data_stories,
            },
        )

    @app.get("/racing-data/{slug}", response_class=HTMLResponse)
    def racing_data_story(request: Request, slug: str) -> HTMLResponse:
        response = editorial_detail(request, catalog(detail=("note", slug)), "note", slug)
        if response is not None:
            return response
        story = data_stories.get(slug)
        if story is None:
            raise HTTPException(status_code=404, detail="데이터 해설 글을 찾을 수 없습니다.")
        return templates.TemplateResponse(
            request=request,
            name="racing_data/detail.html",
            context={
                "mobile_view": _is_mobile_request(request),
                "story": story,
                "editorial": EditorialPage(
                    story["title"], story["description"], "마필로그 노트", "/racing-data",
                    published=story["date"], citation=(story.get("source") or {}).get("url"),
                ),
            },
        )

    def public_policy(request: Request, info_page: str) -> HTMLResponse:
        operator_name, contact_email = _public_policy_contact()
        return templates.TemplateResponse(
            request=request,
            name="public_info.html",
            context={
                "info_page": info_page,
                "mobile_view": _is_mobile_request(request),
                "operator_name": operator_name,
                "operator_brand": "마필로그 운영자",
                "contact_email": contact_email,
                "privacy_noindex": True,
                "terms_version": TERMS_VERSION,
                "privacy_version": PRIVACY_VERSION,
                "age_version": AGE_VERSION,
            },
        )

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy_notice(request: Request) -> HTMLResponse:
        return public_policy(request, "privacy")

    @app.get("/terms", response_class=HTMLResponse)
    def member_terms(request: Request) -> HTMLResponse:
        return public_policy(request, "terms")

    @app.get("/schedule", response_class=HTMLResponse)
    def dashboard(
        request: Request,
        race_date: Annotated[date | None, Query(alias="date")] = None,
        meet: Annotated[str | None, Query()] = None,
        race_id: Annotated[int | None, Query()] = None,
        trial_id: Annotated[int | None, Query()] = None,
    ) -> HTMLResponse:
        mobile_view = _is_mobile_request(request)
        selected_meet = int(meet) if meet and meet.isdigit() else None
        calendar_index = calendar_index_data()
        with session_factory() as session:
            data = load_dashboard(
                session,
                selected_date=race_date,
                selected_meet=selected_meet,
                selected_race_id=race_id,
                selected_trial_id=trial_id,
                mobile_view=mobile_view,
                calendar_index=calendar_index,
                home_path=request.url.path,
            )
        if data.selected_date is not None:
            today = today_seoul()
            for row in data.races:
                history_guard.remember(row.id, data.selected_date, today=today)
        if (
            selected_meet is not None and data.selected_meet is None
            and race_id is None and trial_id is None
        ):
            # A bookmarked venue may have no events on this date.
            target = request.url.remove_query_params("meet")
            return RedirectResponse(
                f"/schedule?{target.query}" if target.query else "/schedule",
                status_code=307, headers={"Cache-Control": "no-store"},
            )
        return templates.TemplateResponse(
            request=request,
            name="mobile/home.html" if mobile_view else "dashboard.html",
            context={
                "active_nav": "races",
                "dashboard": data,
                "schedule_guide": next(
                    (guide for guide in GUIDES if guide.topic == "주행심사"), None
                ) if data.trials or not data.races else None,
            },
        )

    @app.get("/", response_class=HTMLResponse)
    def home(
        request: Request,
        race_date: Annotated[date | None, Query(alias="date")] = None,
        meet: Annotated[str | None, Query()] = None,
        race_id: Annotated[int | None, Query()] = None,
        trial_id: Annotated[int | None, Query()] = None,
    ) -> HTMLResponse:
        if race_date is not None or meet or race_id is not None or trial_id is not None:
            return dashboard(request, race_date, meet, race_id, trial_id)

        now_ms = now_seoul_ms()
        today = today_seoul()
        entry_update_at = pending_entry_update_at(now_ms)
        with session_factory() as session:
            data = load_home_data(session, today=today, now_ms=now_ms)
        # A planned date alone is not a published race card. Keep the magazine
        # visible until runners arrive, even if the expected update is late.
        show_previews = data.race_is_today or data.has_entries
        if show_previews:
            entry_update_at = None
        if entry_update_at is not None:
            data = None
            next_change_ms = int(entry_update_at.timestamp() * 1000)
        else:
            next_change_ms = data.next_change_ms
        if next_change_ms is not None:
            request.state.response_cache_ttl = max(0, min(
                response_cache_ttl("/"), (next_change_ms - now_seoul_ms()) / 1000,
            ))

        def load_recent_race():
            with session_factory() as session:
                return load_home_recent_race(session, today=today)

        def load_results():
            with session_factory() as session:
                return load_home_results(session, today=today)

        results = [] if show_previews else cached(
            ("home-results", today), load_results, ttl=60.0,
        )
        collection = catalog()
        # Keep the three original rotating lesson slots, with newest episodes first.
        lessons = tuple(reversed(collection.guides[-3:]))
        rotation = {original.number: current for original, current in zip(
            GUIDES, lessons, strict=True,
        )}
        features = [
            item if isinstance(item, str) else rotation[item.number]
            for item in home_features(today, include_note=bool(collection.notes))
        ]
        data, beta_highlights = beta_edition.home(data)
        return templates.TemplateResponse(
            request=request,
            name="home_dashboard.html",
            context={
                "active_nav": "home",
                "mobile_view": _is_mobile_request(request),
                "home": data,
                "beta_highlights": beta_highlights,
                "show_previews": show_previews,
                "guides": lessons,
                "intro_guides": collection.guides[:2],
                "features": features,
                "today": today,
                "results": results,
                "chapters": race_video_chapters(data.race_date if data else None),
                "entry_update_at": entry_update_at,
                "next_change_ms": next_change_ms,
                "recent_race": cached(("home-recent-race", today), load_recent_race, ttl=300.0),
                "featured_data_story": collection.featured_data_story,
                "featured_story": next(iter(collection.stories), None),
            },
        )

    @app.get("/api/race-follow", include_in_schema=False)
    def race_follow_schedule(
        race_date: Annotated[date, Query(alias="date")],
        meet: Annotated[int | None, Query(ge=1, le=4)] = None,
    ) -> JSONResponse:
        today = today_seoul()

        def load():
            with session_factory() as session:
                return load_race_follow_schedule(session, race_date, meet)

        # Only the current day is live. Shared short cache bounds polling DB work.
        rows = (
            cached(("race-follow", race_date, meet), load, ttl=10.0)
            if race_date == today else []
        )
        return JSONResponse(
            {"date": race_date.isoformat(), "today": today.isoformat(),
             "serverNow": now_seoul_ms(), "graceMs": RACE_START_FOCUS_GRACE_MS,
             "races": rows},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/calendar", include_in_schema=False)
    def calendar_month(
        month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    ) -> JSONResponse:
        try:
            first_day = date.fromisoformat(f"{month}-01")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="유효한 연월을 입력해 주세요.") from exc
        options = calendar_month_options(calendar_index_data(), first_day)
        return JSONResponse(
            [
                {
                    "date": option.value,
                    "status": option.status,
                    "hasRace": option.has_race,
                    "hasTrial": option.has_trial,
                }
                for option in options
            ],
            headers={"Cache-Control": "public, max-age=30"},
        )

    @app.get("/m", response_class=HTMLResponse)
    def legacy_mobile_dashboard(request: Request) -> RedirectResponse:
        return _permanent_redirect(_legacy_mobile_target(request, "/schedule"))

    @app.get("/races/{race_id}", response_class=HTMLResponse)
    def race_detail(request: Request, race_id: int) -> HTMLResponse:
        if race_id > _MAX_INTERNAL_ID:
            raise HTTPException(status_code=404, detail="경주를 찾을 수 없습니다.")
        mobile = _is_mobile_request(request)
        if _mobile_race_analysis(request):
            return _render_analysis(
                request,
                layout="mobile/base.html",
                template_name="mobile/analysis.html",
                race_date=None,
                history_limit=12,
                race_id=race_id,
                start=None,
                end=None,
                meet=None,
                distance=None,
                grade="",
                race_detail_view=True,
            )
        with session_factory() as session:
            page = load_race_page(session, race_id=race_id)
            if page is None:
                raise HTTPException(status_code=404, detail="경주를 찾을 수 없습니다.")
            article_href = load_race_article_href(
                session, race_date=date.fromisoformat(page.date_iso),
                meet_code=page.meet_code, race_number=page.race_number,
            )
        today = today_seoul()
        history_guard.remember(race_id, date.fromisoformat(page.date_iso), today=today)
        request.state.response_cache_ttl = race_response_cache_ttl(
            page.date_iso, page.status, today=today,
        )
        return templates.TemplateResponse(
            request=request,
            name="race_detail.html",
            context={
                "active_nav": "races",
                "page": page,
                "full_detail": mobile,
                "article_href": article_href,
            },
        )

    @app.get("/running-trials/{trial_id}", response_class=HTMLResponse)
    def running_trial_detail(request: Request, trial_id: int) -> HTMLResponse:
        if trial_id > _MAX_INTERNAL_ID:
            raise HTTPException(status_code=404, detail="주행심사를 찾을 수 없습니다.")
        with session_factory() as session:
            page = load_running_trial_page(session, trial_id=trial_id)
        if page is None:
            raise HTTPException(status_code=404, detail="주행심사를 찾을 수 없습니다.")
        return templates.TemplateResponse(
            request=request,
            name="running_trial_detail.html",
            context={"active_nav": "races", "page": page},
        )

    @app.get("/racecourses/{course}/distances/{distance}", response_class=HTMLResponse)
    @app.get("/racecourses/{course}/distances", response_class=HTMLResponse)
    def course_distances(
        request: Request,
        course: str,
        year: Annotated[int | None, Query(ge=0, le=9999)] = None,
        distance: int = 0,
        grade: str = "",
        page: Annotated[int, Query(ge=1)] = 1,
        view: str = "",
        band: str = "",
    ) -> Response:
        if course not in ("jeju", "seoul", "busan", "yeongcheon"):
            raise HTTPException(status_code=404, detail="지원하지 않는 경마장입니다.")
        distance_landing = "distance" in request.path_params
        if not 0 <= distance <= 10000 or (distance_landing and not 800 <= distance <= 4000):
            raise HTTPException(status_code=422, detail="지원하지 않는 경주 거리입니다.")
        if distance_landing and request.path_params["distance"] != str(distance):
            suffix = f"?{request.url.query}" if request.url.query else ""
            return _permanent_redirect(f"/racecourses/{course}/distances/{distance}{suffix}")
        if (
            not distance_landing and 800 <= distance <= 4000
            and all(key == "distance" or is_presentation_parameter(key)
                    for key in request.query_params)
        ):
            return _permanent_redirect(f"/racecourses/{course}/distances/{distance}")
        if view not in {"", "trials"}:
            raise HTTPException(status_code=422, detail="지원하지 않는 보기입니다.")
        selected_view = "trials" if view == "trials" else "regular"
        if selected_view == "trials":
            grade = ""
        meet_code = {"seoul": 1, "jeju": 2, "busan": 3, "yeongcheon": 4}[course]
        benchmark_enabled = selected_view == "regular" and meet_code in {1, 3} and distance == 1200
        if band and (not benchmark_enabled or band not in BENCHMARK_BANDS):
            raise HTTPException(status_code=422, detail="지원하지 않는 함수율 기준입니다.")
        selected_band = (band or "건조") if benchmark_enabled else ""
        allowed_grades = GRADE_LABELS if meet_code == 2 else SEOUL_GRADE_LABELS
        if grade and grade not in allowed_grades:
            raise HTTPException(status_code=422, detail="지원하지 않는 등급입니다.")
        with session_factory() as session:
            data = load_distance_page(
                session, year=year, distance=distance, grade=grade, page=page,
                meet_code=meet_code, view=selected_view, band=selected_band,
                cache=lambda key, loader: cached(key, loader, ttl=120.0),
            )
        if distance_landing and selected_view == "regular" and not data["total"]:
            raise HTTPException(status_code=404, detail="해당 거리의 경주 기록이 없습니다.")
        # Keep filter links on the existing query interface. Unfiltered distance
        # navigation points directly at indexable representative pages.
        if selected_view == "regular" and year is None and not grade and not band:
            for item in data["distances"]:
                if 800 <= item["distance"] <= 4000:
                    item["url"] = f"/racecourses/{course}/distances/{item['distance']}"
        return templates.TemplateResponse(
            request=request, name="distance_page.html",
            context={
                "active_nav": "distances",
                "data": data,
                "map_distance": distance if selected_view == "regular"
                and distance in COURSE_MAP_DISTANCES[meet_code] else None,
            },
        )

    @app.get("/racecourses/{course}/course", response_class=HTMLResponse)
    def course_map(
        request: Request,
        course: str,
        distance: Annotated[int | None, Query(ge=800, le=4000)] = None,
    ) -> HTMLResponse:
        meet_codes = {"seoul": 1, "jeju": 2, "busan": 3, "yeongcheon": 4}
        meet_code = meet_codes.get(course)
        if meet_code is None:
            raise HTTPException(status_code=404, detail="지원하지 않는 경마장입니다.")

        if distance is not None and distance not in COURSE_MAP_DISTANCES[meet_code]:
            raise HTTPException(status_code=404, detail="지원하지 않는 경주 거리입니다.")
        default_distances = {1: 1400, 2: 1200, 3: 1600, 4: 1400}
        track = build_racecourse_map(
            meet_code=meet_code,
            distance_m=distance if distance is not None else default_distances[meet_code],
        )
        if track is None or not track.supported_distance:
            raise HTTPException(status_code=404, detail="지원하지 않는 경주 거리입니다.")

        page = SimpleNamespace(
            course_name=track.course_name,
            meet_code=meet_code,
            distance_m=track.distance_m,
            distance=f"{track.distance_m:,}m",
            racecourse_map=track,
            map_checkpoints=(jeju_course_checkpoints(track.distance_m) if meet_code == 2 else []),
        )
        return templates.TemplateResponse(
            request=request,
            name="course_map_page.html",
            context={
                "active_nav": "distances",
                "page": page,
                "is_course_explorer": True,
            },
        )

    def _analysis_data(
        request: Request,
        *,
        race_id: int | None,
        start: date | None,
        end: date | None,
        meet: int | None,
        distance: int | None,
        grade: str,
        race_date: date | None = None,
        history_limit: int = 12,
    ) -> _CachedAnalysis:
        if start and end and start > end:
            raise HTTPException(status_code=422, detail="시작일은 종료일보다 늦을 수 없습니다.")
        if race_id is not None and race_id > _MAX_INTERNAL_ID:
            raise HTTPException(status_code=404, detail="지정한 경주를 찾을 수 없습니다.")

        # The loader supports two history depths and does not use the legacy
        # horse, jockey or search query parameters accepted by the endpoints.
        history_limit = 60 if history_limit == 60 else 12
        today = getattr(request.state, "analysis_request_day", None) or today_seoul()
        key = _AnalysisKey(
            race_id, race_date, today if race_date is None else None,
            history_limit, start, end, meet, distance, grade,
        )
        explicit_historical_date = (
            race_date is not None and is_historical_race_date(race_date, today=today)
        )
        by_race_id = race_date is None and race_id is not None

        warm = getattr(request.state, "warm_analysis", None)
        if warm is not None and warm[0] == key:
            return warm[1]
        result = cached_analysis(key, today=today)
        if result is not None:
            return result
        with cache_key_locks.hold(key):
            result = cached_analysis(key, today=today)
            if result is not None:
                return result
            loaded_at = monotonic()
            with session_factory() as session:
                page = load_race_analysis_page(
                    session,
                    race_id=race_id,
                    race_date=race_date,
                    history_limit=history_limit,
                    start=start,
                    end=end,
                    meet=meet,
                    distance=distance,
                    grade=grade,
                )
            selected = page.selected_race
            use_historical_cache = explicit_historical_date or (
                by_race_id and selected is not None
                and is_historical_race_date(date.fromisoformat(selected.date), today=today)
            )
            ttl = LIVE_RESPONSE_TTL
            if (
                use_historical_cache and selected is not None and selected.status == "completed"
                and all(race.status in {"completed", "cancelled"} for race in page.races)
            ):
                ttl = historical_analysis_ttl
            result = _CachedAnalysis(page, loaded_at + ttl)
            cache = historical_analysis_cache if use_historical_cache else page_cache
            cache.set(key, result, ttl=ttl, now=loaded_at)
            return result

    def _render_analysis(
        request: Request,
        *,
        layout: str,
        template_name: str,
        race_date: date | None,
        history_limit: int,
        race_id: int | None,
        start: date | None,
        end: date | None,
        meet: int | None,
        distance: int | None,
        grade: str,
        race_detail_view: bool = False,
    ) -> HTMLResponse:
        analysis = _analysis_data(
            request,
            race_id=race_id,
            race_date=race_date,
            history_limit=history_limit,
            start=start,
            end=end,
            meet=meet,
            distance=distance,
            grade=grade,
        )
        page = analysis.page
        request.state.response_cache_expires_at = analysis.expires_at
        request.state.response_cache_ttl = max(0, analysis.expires_at - monotonic())
        if race_id is not None and page.selected_race is None:
            raise HTTPException(status_code=404, detail="지정한 경주를 찾을 수 없습니다.")
        today = today_seoul()
        for card in page.races:
            history_guard.remember(card.id, date.fromisoformat(card.date), today=today)
        article_href = None
        if (selected := page.selected_race) is not None:
            selected_day = date.fromisoformat(selected.date)
            request.state.analysis_race_date = selected_day
            if not race_detail_view or race_id == selected.id:
                article_href = beta_edition.race_article_href(
                    race_date=selected_day,
                    meet_code=selected.meet_code,
                    race_number=selected.number,
                )
                if article_href is None:
                    def load_day_article_slugs():
                        with session_factory() as session:
                            return load_race_article_slugs(session, {selected_day})

                    article_slugs = cached(
                        ("race-article-slugs", selected_day), load_day_article_slugs,
                        cache=(historical_analysis_cache
                               if is_historical_race_date(selected_day, today=today) else None),
                    )
                    identity = (selected_day, selected.meet_code, selected.number)
                    if slug := article_slugs.get(identity):
                        article_href = f"/articles/{slug}"
        calendar = None
        if template_name == "analysis.html":
            index = calendar_index_data()
            selected_day = date.fromisoformat(page.selected_date)
            days = [item.day for item in index.days]
            calendar = {
                "selected_date": selected_day,
                "selected_meet": (
                    page.selected_race.meet_code if page.selected_race else page.filters["meet"]
                ),
                "calendar_dates": calendar_month_options(index, selected_day),
                "calendar_min_date": min(days) if days else None,
                "calendar_max_date": max(days) if days else None,
                "prev_date": max((day for day in days if day < selected_day), default=None),
                "next_date": min((day for day in days if day > selected_day), default=None),
            }
        analysis_tab = request.query_params.get("tab", "forecast")
        if analysis_tab not in {"forecast", "field", "records", "overview", "pace", "memo"}:
            analysis_tab = "forecast"
        forecast = None
        if page.selected_race is not None and (
            template_name != "analysis.html" or analysis_tab == "forecast"
        ):
            selected = page.selected_race
            selected_day = date.fromisoformat(selected.date)

            def load_forecast():
                with session_factory() as session:
                    return load_forecast_page(
                        session,
                        selected_date=selected_day,
                        meet=selected.meet_code,
                        race_id=selected.id,
                    )

            forecast = cached(
                ("forecast-embed", selected.id, selected_day, selected.meet_code),
                load_forecast,
                cache=(historical_analysis_cache
                       if is_historical_race_date(selected_day, today=today_seoul()) else None),
            )
        runner_payload = []
        for runner in page.runners:
            if template_name != "analysis.html":
                item = asdict(runner)
            elif analysis_tab == "field":
                item = asdict(runner)
                # Keep the complete bounded history for the saved same-distance
                # filter, with the conditions and sections used by the summary table.
                item["history"] = [{
                    **{key: row[key] for key in (
                        "date", "distance", "grade", "horse_number", "track_moisture_percent",
                        "finish", "finish_position", "valid_finish", "time", "early_position",
                        "meet", "race_number", "condition", "jockey", "carried_weight",
                        "body_weight", "field_size", "video_url",
                    )},
                    "section_details": {code: {
                        key: value for key, value in cell.items()
                        if key in {
                            "time", "time_ms", "raw_time_ms", "display",
                            "label", "note", "position",
                        }
                    } for code, cell in row["section_details"].items()
                        if code in {"S1F", "G3F", "G1F"}},
                } for row in item["history"]]
                item["trials"] = [{
                    **{key: row[key] for key in (
                        "date", "meet", "number", "distance", "condition", "horse_number",
                        "jockey", "carried_weight", "body_weight", "finish", "judgement",
                        "reason", "time", "field_size", "video_url",
                    )},
                    "section_details": {code: {
                        key: value for key, value in cell.items()
                        if key in {
                            "time", "time_ms", "raw_time_ms", "display",
                            "label", "note", "position",
                        }
                    } for code, cell in row["section_details"].items()
                        if code in {"S1F", "G3F", "G1F"}},
                } for row in item["trials"]]
                item.pop("training", None)
                item.pop("start_training", None)
            elif analysis_tab == "records":
                item = {key: getattr(runner, key) for key in (
                    "entry_id", "horse_id", "number", "horse", "jockey", "history_total",
                    "training", "start_training", "training_summary", "jockey_stats",
                    "combination_stats",
                )}
            else:
                item = {"entry_id": runner.entry_id, "horse_id": runner.horse_id}
            runner_payload.append(item)
        fragment = (
            template_name == "analysis.html"
            and layout == "base.html"
            and request.headers.get("x-analysis-fragment") == "workspace"
        )
        return templates.TemplateResponse(
            request=request,
            name=template_name,
            headers={"X-Analysis-Fragment": "workspace"} if fragment else None,
            context={
                "layout": "_analysis_fragment_base.html" if fragment else layout,
                "active_nav": "races" if race_detail_view else "analysis",
                "analysis_tab": analysis_tab,
                "analysis_workspace": template_name == "analysis.html",
                "analysis_mobile": layout == "mobile/base.html",
                "race_status_labels": {
                    race.id: race_status(race.status, race.scheduled_at_ms)[1]
                    for race in page.races
                } if template_name == "mobile/analysis.html" else {},
                "page": page,
                "article_href": article_href,
                "forecast": forecast,
                "calendar": calendar,
                "analysis_payload": {
                    "race": asdict(page.selected_race) if page.selected_race else None,
                    "runners": runner_payload,
                },
            },
        )

    @app.get("/analysis", response_class=HTMLResponse, response_model=None)
    def analysis_workspace(
        request: Request,
        race_date: Annotated[date | None, Query(alias="date")] = None,
        history_limit: Annotated[int, Query(ge=1, le=60)] = 12,
        race_id: Annotated[int | None, Query(ge=1)] = None,
        start: Annotated[date | None, Query()] = None,
        end: Annotated[date | None, Query()] = None,
        meet: Annotated[int | None, Query(ge=1, le=4)] = None,
        distance: Annotated[int | None, Query(ge=800, le=4000)] = None,
        grade: Annotated[str, Query(max_length=50)] = "",
        horse: Annotated[list[int] | None, Query()] = None,
        jockey_id: Annotated[int | None, Query(ge=1)] = None,
        q: Annotated[str, Query(max_length=50)] = "",
    ) -> HTMLResponse:
        # The six-tab workspace is responsive. /races/{id} keeps the phone
        # result/entry accordion and its independent loading contract.
        return _render_analysis(
            request,
            layout="mobile/base.html" if _is_mobile_request(request) else "base.html",
            template_name="analysis.html",
            race_date=race_date,
            history_limit=history_limit,
            race_id=race_id,
            start=start,
            end=end,
            meet=meet,
            distance=distance,
            grade=grade,
        )

    @app.get("/m/analysis", response_class=HTMLResponse)
    def legacy_mobile_analysis(request: Request) -> RedirectResponse:
        race_id = request.query_params.get("race_id", "")
        entry_id = request.query_params.get("entry", "")
        fragment = f"entry-{entry_id}" if entry_id.isdecimal() else ""
        if race_id.isdecimal():
            return _permanent_redirect(f"/races/{race_id}{f'#{fragment}' if fragment else ''}")
        return _permanent_redirect(
            _legacy_mobile_target(
                request,
                "/analysis",
                exclude=frozenset({"entry"}),
                fragment=fragment,
            )
        )

    @app.get("/api/analysis/export.csv")
    def analysis_export(
        request: Request,
        race_date: Annotated[date | None, Query(alias="date")] = None,
        history_limit: Annotated[int, Query(ge=1, le=60)] = 12,
        race_id: Annotated[int | None, Query(ge=1)] = None,
        start: Annotated[date | None, Query()] = None,
        end: Annotated[date | None, Query()] = None,
        meet: Annotated[int | None, Query(ge=1, le=4)] = None,
        distance: Annotated[int | None, Query(ge=800, le=4000)] = None,
        grade: Annotated[str, Query(max_length=50)] = "",
        horse: Annotated[list[int] | None, Query()] = None,
        jockey_id: Annotated[int | None, Query(ge=1)] = None,
        q: Annotated[str, Query(max_length=50)] = "",
    ) -> PlainTextResponse:
        page = _analysis_data(
            request,
            race_id=race_id,
            race_date=race_date,
            history_limit=history_limit,
            start=start,
            end=end,
            meet=meet,
            distance=distance,
            grade=grade,
        ).page
        if race_id is not None and page.selected_race is None:
            raise HTTPException(status_code=404, detail="지정한 경주를 찾을 수 없습니다.")
        output = StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=[
                "date",
                "meet",
                "race",
                "distance",
                "grade",
                "track_condition",
                "horse",
                "jockey",
                "finish",
                "time",
                *page.section_codes,
            ],
        )
        writer.writeheader()
        for row in page.rows:
            writer.writerow({key: row.get(key, "—") for key in writer.fieldnames})
        return PlainTextResponse(
            output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=horse-analysis.csv"},
        )

    @app.get("/api/predictions")
    def predictions_api() -> dict[str, object]:
        with session_factory() as session:
            page = load_prediction_ledger(session)
        return {
            "prospective": {
                "publications": page.live_publications,
                "settlements": page.live_settlements,
                "scored_races": page.aggregate_scored_races,
                "win_log_loss": page.aggregate_win_log_loss,
                "ece": page.aggregate_ece,
                "top1": page.aggregate_top1,
            },
            "historical_publications": page.historical_publications,
            "runs": [
                {
                    "public_id": row.public_id,
                    "mode": row.mode,
                    "race_date": row.race_date,
                    "published_at": row.published_at,
                    "races": row.race_count,
                    "entries": row.entry_count,
                    "status": row.status,
                    "win_log_loss": row.win_log_loss,
                    "top1": row.top1,
                    "prediction_hash": row.hash_short,
                }
                for row in page.rows
            ],
        }

    def entity_list_response(
        request: Request, kind_slug: str, q: str, page: int, sort: str,
        meet: int | None, grade: str, origin: str, *, horse_list_page: bool = False,
        period: str = "career", status: str = "",
    ) -> HTMLResponse:
        if kind_slug not in ENTITY_KINDS:
            raise HTTPException(status_code=404, detail="Not found")
        period = (period if kind_slug in {"jockeys", "owners", "trainers"}
                  and period in {"month", "year"} else "career")
        is_horse = kind_slug == "horses"
        is_search = bool(q.strip())
        directory_only = is_horse and not horse_list_page and not is_search
        # Browsing starts with active horses. Name searches include former horses by default.
        if not (is_horse and is_search):
            status = "active"
        elif status not in {"active", "retired", "all"}:
            status = "all"

        def load():  # type: ignore[no-untyped-def]
            with session_factory() as session:
                return load_entity_list(
                    session, kind_slug=kind_slug, query=q, page=page,
                    search_official_id=not is_horse,
                    page_size=DEFAULT_PAGE_SIZE, sort=sort, status=status,
                    meet=meet, grade=grade, origin=origin,
                    directory_only=directory_only, include_summary=directory_only, period=period,
                )

        data = cached(
            ("entity-list", kind_slug, q, page, sort, status, meet, grade, origin,
             directory_only, period), load, ttl=60.0,
        )
        if data is None:
            raise HTTPException(status_code=404, detail="Not found")
        return templates.TemplateResponse(
            request=request, name="horses/search.html" if is_horse else "entity_list.html",
            context={
                "active_nav": kind_slug, "page_data": data,
                "data": data, "summary": data.horse_summary, "region": data.meet_filter,
                "status": data.status_filter, "grades": HORSE_GRADE_LABELS,
                "origins": ORIGIN_LABELS, "meets": {1: "서울", 3: "부산", 2: "제주"},
                "mobile_view": _is_mobile_request(request),
            },
        )

    @app.get("/horses/list", response_class=HTMLResponse)
    def horse_list(
        request: Request,
        q: Annotated[str, Query(max_length=100)] = "",
        page: Annotated[int, Query(ge=1)] = 1,
        sort: Annotated[str, Query()] = "rating",
        meet: Annotated[int | None, Query(ge=0, le=3)] = None,
        status: Annotated[str, Query(max_length=16)] = "",
        grade: Annotated[str, Query(max_length=20)] = "",
        origin: Annotated[str, Query(max_length=20)] = "",
    ) -> HTMLResponse:
        return entity_list_response(
            request, "horses", q, page, sort, meet or None, grade, origin,
            horse_list_page=True, status=status,
        )

    @app.get("/{kind_slug}", response_class=HTMLResponse)
    def entity_list(
        request: Request,
        kind_slug: str,
        q: Annotated[str, Query(max_length=100)] = "",
        page: Annotated[int, Query(ge=1)] = 1,
        sort: Annotated[str, Query()] = "",
        meet: Annotated[int | None, Query(ge=1, le=3)] = None,
        grade: Annotated[str, Query(max_length=20)] = "",
        origin: Annotated[str, Query(max_length=20)] = "",
        period: Annotated[str, Query(max_length=16)] = "career",
    ) -> HTMLResponse:
        return entity_list_response(
            request, kind_slug, q, page, sort, meet, grade, origin, period=period,
        )

    @app.get("/{kind_slug}/{entity_key}", response_class=HTMLResponse)
    def entity_detail(
        request: Request,
        kind_slug: str,
        entity_key: str,
        tab: Annotated[str, Query(max_length=16)] = "profile",
        period: Annotated[str, Query(max_length=10)] = "career",
    ) -> Response:
        if kind_slug not in ENTITY_KINDS or "\0" in entity_key:
            raise HTTPException(status_code=404, detail="Not found")
        period = period if kind_slug == "jockeys" and period in {"month", "year"} else "career"

        def load_detail():
            with session_factory() as session:
                data = load_entity_detail(
                    session, kind_slug=kind_slug, official_id=entity_key, partner_period=period,
                )
                official_id = None
                if data is None and entity_key.isdecimal():
                    internal_id = int(entity_key)
                    if internal_id <= _MAX_INTERNAL_ID:
                        official_id = load_entity_official_id(
                            session, kind_slug=kind_slug, internal_id=internal_id,
                        )
                workspace = {}
                if data is not None:
                    if kind_slug == "horses":
                        workspace = horse_workspace(session, data)
                    else:
                        workspace = {"stats": load_people_stats(session, data)}
                return data, official_id, workspace

        data, official_id, workspace = cached(
            ("entity-detail", kind_slug, entity_key, period), load_detail,
            ttl=20.0 if kind_slug == "horses" else 60.0,
        )
        if data is None and official_id is not None:
            target = request.url.replace(path=f"/{kind_slug}/{quote(official_id, safe='')}")
            return _permanent_redirect(target.path + (f"?{target.query}" if target.query else ""))
        if data is None:
            raise HTTPException(status_code=404, detail="Not found")
        detail_tabs = {
            "horses": {"profile", "records", "evaluation", "history", "family"},
            "jockeys": {"profile", "records", "performance", "partners"},
            "trainers": {"profile", "records", "performance", "managed"},
            "owners": {"profile", "records", "performance", "horses"},
        }[kind_slug]
        horse_story = None
        if kind_slug == "horses":
            horse_story = next(
                (story for story in catalog().stories if story.horse_id == data.official_id), None,
            )
        return templates.TemplateResponse(
            request=request,
            name="horses/profile.html" if kind_slug == "horses" else "entity_detail.html",
            context={
                "active_nav": kind_slug, "detail": data, **workspace,
                "mobile_view": _is_mobile_request(request),
                "horse_tab": tab if tab in detail_tabs else "profile",
                "horse_story": horse_story,
            },
        )

    # Compress server-rendered HTML after application caching so large pages do
    # not generate avoidable internet egress charges.
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    return app


app = create_app()

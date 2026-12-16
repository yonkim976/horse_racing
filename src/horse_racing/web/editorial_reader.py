"""Bounded, published-only editorial reads for the public site."""

import json
import logging
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC
from math import isfinite
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter
from sqlalchemy import (
    JSON,
    LargeBinary,
    Row,
    Text,
    and_,
    bindparam,
    case,
    cast,
    func,
    literal_column,
    or_,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from horse_racing.content_document import MAX_CONTENT_BYTES, validate_content_json
from horse_racing.content_fields import Caption, HorseId, Label
from horse_racing.content_store import editorial_heads, editorial_revisions
from horse_racing.web.editorial_layouts import card_fields
from horse_racing.web.security import BoundedEventSampler, BoundedTTLCache, SyncLockRegistry

_LOGGER = logging.getLogger(__name__)
_SEOUL = ZoneInfo("Asia/Seoul")
_MAX_CATALOG_ITEMS = 500
_NAMED_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_GUIDE_SLUG = re.compile(r"[1-9][0-9]{0,8}")
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_TITLE = TypeAdapter(Label)
_SUMMARY = TypeAdapter(Caption)
_HORSE_ID = TypeAdapter(HorseId)

_heads = editorial_heads.c
_revisions = editorial_revisions.c
_document = _revisions.document
_published = editorial_heads.join(
    editorial_revisions,
    and_(
        _heads.kind == _revisions.kind,
        _heads.slug == _revisions.slug,
        _heads.published_revision == _revisions.revision,
    ),
)


@dataclass(frozen=True, slots=True)
class PublishedItem:
    kind: str
    slug: str
    revision: int
    title: str
    summary: str
    published_date: str  # Original issue date for migrated notes, otherwise revision date in Korea.
    video_id: str | None
    horse_name: str | None
    horse_id: str | None
    layout: str | None = None
    presentation: dict | None = None


def _bounded_json_field(field, max_chars: int, name: str):
    # Keep JSON types through the projection. An oversized value is invalid
    # even for an optional field, while an absent field can be accepted.
    return case(
        (func.length(cast(field, Text)) > max_chars * 12 + 2, literal_column("'\"\"'", type_=JSON)),
        else_=field,
    ).label(name)


# Only the seven migrated keys have rich card fields. Fetch them in the same
# snapshot, without loading the body of every other article or running N+1 reads.
_migrated = or_(
    and_(_heads.kind == "guide", _heads.slug.in_(("1", "2", "3", "4", "5"))),
    and_(_heads.kind == "story", _heads.slug == "gangpungma"),
    and_(_heads.kind == "note", _heads.slug == "seoul-1200m-section-times"),
)
_CATALOG = (
    select(
        _heads.kind,
        _heads.slug,
        _heads.published_revision,
        _revisions.created_at,
        _bounded_json_field(_document["layout"], 20, "layout"),
        case(
            (and_(
                _migrated,
                _document["layout"].as_string().is_not(None),
                func.length(cast(_document, Text)) <= MAX_CONTENT_BYTES * 3,
            ), _document),
        ).label("edition"),
        _bounded_json_field(_document["kind"], 5, "document_kind"),
        _bounded_json_field(_document["slug"], 120, "document_slug"),
        _bounded_json_field(_document["title"], 120, "title"),
        _bounded_json_field(_document["summary"], 400, "summary"),
        _bounded_json_field(_document["video"]["video_id"], 11, "video_id"),
        _bounded_json_field(_document["horse"]["name"], 120, "horse_name"),
        _bounded_json_field(_document["horse"]["horse_id"], 30, "horse_id"),
    )
    .select_from(_published)
    .order_by(_revisions.created_at.desc(), _heads.kind, _heads.slug)
    .limit(_MAX_CATALOG_ITEMS + 1)
)

_DETAIL = (
    select(_document)
    .select_from(_published)
    .where(
        _heads.kind == bindparam("kind"),
        _heads.slug == bindparam("slug"),
        _heads.published_revision == bindparam("revision"),
    )
)
# The stored JSON can include whitespace or ASCII escapes. Revalidation
# checks the exact compact UTF-8 size after the bounded database read.
_stored_text = cast(_document, Text)
_DETAIL_POSTGRES = _DETAIL.where(func.octet_length(_stored_text) <= MAX_CONTENT_BYTES * 3)
_DETAIL_SQLITE = _DETAIL.where(
    func.length(cast(_stored_text, LargeBinary)) <= MAX_CONTENT_BYTES * 3
)


def _valid_key(kind: str, slug: str) -> bool:
    if kind == "guide":
        return bool(_GUIDE_SLUG.fullmatch(slug))
    return kind in ("story", "note") and len(slug) <= 120 and bool(_NAMED_SLUG.fullmatch(slug))


def _catalog_item(row: Row) -> PublishedItem | None:
    kind, slug = row.kind, row.slug
    if (
        not _valid_key(kind, slug)
        or row.published_revision <= 0
        or (row.document_kind, row.document_slug) != (kind, slug)
    ):
        return None

    video_id = row.video_id
    if video_id is not None and (
        kind == "note" or not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id)
    ):
        return None

    horse_name = horse_id = None
    try:
        if kind == "story":
            if video_id is None:
                return None
            horse_name = _TITLE.validate_python(row.horse_name, strict=True)
            horse_id = _HORSE_ID.validate_python(row.horse_id, strict=True)
        elif row.horse_name is not None or row.horse_id is not None:
            return None
        title = _TITLE.validate_python(row.title, strict=True)
        summary = _SUMMARY.validate_python(row.summary, strict=True)
    except ValueError:
        return None

    fields = None
    original_date = None
    if row.layout is not None:
        try:
            doc = validate_content_json(_json_bytes(row.edition))
            fields = card_fields(doc)
            original_date = doc.get("date")
        except (KeyError, TypeError, ValueError, RecursionError):
            return None
    created_at = row.created_at
    if created_at.tzinfo is None:
        # SQLite stores the same UTC timestamp without its offset.
        created_at = created_at.replace(tzinfo=UTC)
    return PublishedItem(
        kind=kind,
        slug=slug,
        revision=row.published_revision,
        title=title,
        summary=summary,
        layout=row.layout,
        presentation=fields,
        published_date=original_date or created_at.astimezone(_SEOUL).date().isoformat(),
        video_id=video_id,
        horse_name=horse_name,
        horse_id=horse_id,
    )


def _json_bytes(document: dict) -> bytes:
    return json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


@dataclass(frozen=True, slots=True)
class _CatalogSnapshot:
    expires_at: float
    items: tuple[PublishedItem, ...]
    revisions: dict[tuple[str, str], int]
    has_more: bool = False


class EditorialReader:
    def __init__(
        self,
        session_factory: Callable[[], AbstractContextManager[Session]],
        *,
        ttl_seconds: float = 20,
    ) -> None:
        if not isfinite(ttl_seconds) or ttl_seconds < 0:
            raise ValueError("ttl_seconds must be finite and nonnegative")
        self._session_factory = session_factory
        self._ttl_seconds = ttl_seconds
        self._catalog_lock = Lock()
        self._snapshot = _CatalogSnapshot(0, (), {})
        self._detail_locks = SyncLockRegistry[tuple[str, str, int]](stripes=8)
        self._details = BoundedTTLCache[tuple[str, str, int], bytes](
            max_entries=128,
            max_bytes=8 * 1024 * 1024,
            size_of=len,
        )
        self._warnings = BoundedEventSampler(max_keys=3, events_per_window=1)

    def _warn(self, category: str) -> None:
        should_log, _ = self._warnings.should_log(category, now=monotonic())
        if should_log:
            _LOGGER.warning("Editorial %s", category)

    def _catalog_snapshot(self) -> _CatalogSnapshot:
        with self._catalog_lock:
            started = monotonic()
            if self._snapshot.expires_at > started:
                return self._snapshot
            expires_at = started + self._ttl_seconds
            has_more = False
            try:
                with self._session_factory() as session:
                    rows = session.execute(_CATALOG).all()
                has_more = len(rows) > _MAX_CATALOG_ITEMS
                rows = rows[:_MAX_CATALOG_ITEMS]
                items = tuple(item for row in rows if (item := _catalog_item(row)) is not None)
                if len(items) < len(rows):
                    self._warn("catalog skipped invalid summaries")
            except (SQLAlchemyError, OSError, RuntimeError, ValueError):
                self._warn("catalog query failed")
                items = ()
            if self._ttl_seconds and expires_at <= monotonic():
                items = ()
            self._snapshot = _CatalogSnapshot(
                expires_at,
                items,
                {(item.kind, item.slug): item.revision for item in items},
                has_more,
            )
            return self._snapshot

    def catalog(self, *, detail: tuple[str, str] | None = None) -> tuple[PublishedItem, ...]:
        snapshot = self._catalog_snapshot()
        if (detail is None or not snapshot.has_more or detail in snapshot.revisions
                or not _valid_key(*detail)):
            return snapshot.items
        # Keep older permalinks reachable without growing the shared catalog.
        try:
            kind, slug = detail
            query = _CATALOG.where(_heads.kind == kind, _heads.slug == slug).limit(1)
            with self._session_factory() as session:
                row = session.execute(query).one_or_none()
            item = _catalog_item(row) if row is not None else None
            if item is not None:
                return (*snapshot.items, item)
        except (SQLAlchemyError, OSError, RuntimeError, ValueError):
            self._warn("catalog query failed")
        return snapshot.items

    def _load_document(self, kind: str, slug: str, revision: int) -> bytes:
        try:
            with self._session_factory() as session:
                statement = (
                    _DETAIL_POSTGRES
                    if session.get_bind().dialect.name == "postgresql"
                    else _DETAIL_SQLITE
                )
                raw = session.execute(
                    statement, {"kind": kind, "slug": slug, "revision": revision}
                ).scalar_one_or_none()
        except (SQLAlchemyError, OSError, RuntimeError, ValueError):
            self._warn("document query failed")
            return b""

        if raw is None:
            return b""
        try:
            clean = validate_content_json(_json_bytes(raw))
            if (clean["kind"], clean["slug"]) != (kind, slug):
                raise ValueError
            return _json_bytes(clean)
        except (ValueError, TypeError, RecursionError):
            self._warn("document validation failed")
            return b""

    def document(
        self, kind: str, slug: str, *, expected_revision: int | None = None
    ) -> dict | None:
        if not _valid_key(kind, slug):
            return None
        snapshot = self._catalog_snapshot()
        revision = snapshot.revisions.get((kind, slug))
        if revision is None and snapshot.has_more and expected_revision is not None:
            # The detail query still joins against the current published pointer.
            revision = expected_revision
        if revision is None or (expected_revision is not None and revision != expected_revision):
            return None
        key = (kind, slug, revision)
        payload = self._details.get(key, now=monotonic())
        if payload is not None:
            return json.loads(payload) if payload else None
        with self._detail_locks.hold(key):
            now = monotonic()
            if self._ttl_seconds and now >= snapshot.expires_at:
                return None
            payload = self._details.get(key, now=now)
            if payload is None:
                payload = self._load_document(*key)
                now = monotonic()
                if self._ttl_seconds and now >= snapshot.expires_at:
                    return None
                self._details.set(key, payload, ttl=snapshot.expires_at - now, now=now)
        return json.loads(payload) if payload else None

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from sqlalchemy import event
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker

from horse_racing import content_store
from horse_racing.content_document import MAX_CONTENT_BYTES
from horse_racing.db.engine import create_engine_for_url
from horse_racing.web import editorial_reader
from horse_racing.web.editorial_reader import EditorialReader


@pytest.fixture
def editorial_logs(monkeypatch, caplog):
    # Alembic's logging config may have disabled the logger in another test.
    logger = editorial_reader._LOGGER
    monkeypatch.setattr(logger, "disabled", False)
    logger.addHandler(caplog.handler)
    try:
        yield caplog
    finally:
        logger.removeHandler(caplog.handler)


@pytest.fixture
def db(tmp_path):
    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'editorial.sqlite3'}")
    content_store.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(db):
    return sessionmaker(db)


@pytest.fixture
def statements(db):
    log = []

    def record(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.lstrip().startswith("SELECT"):
            log.append(statement)

    event.listen(db, "before_cursor_execute", record)
    return log


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(editorial_reader, "monotonic", lambda: now[0])
    return now


def _guide(slug="1", *, title="가이드") -> dict:
    return {
        "kind": "guide",
        "slug": slug,
        "title": title,
        "summary": "경주를 읽는 법",
        "blocks": [{"type": "paragraph", "text": "한 문단"}],
    }


def _publish(session, doc):
    content_store.save_draft(session, doc, expected_version=0)
    content_store.publish(session, doc["kind"], doc["slug"], revision=1, expected_version=1)


def test_catalog_shows_current_revision_projection_and_korea_creation_date(sessions, statements):
    story = {
        **_guide("1", title="마필 이야기"),
        "kind": "story",
        "horse": {"horse_id": "000123", "name": "이야기 마필"},
        "video": {"video_id": "abcd_efgh-i"},
    }
    guide = _guide("1")
    note = {
        **_guide("note", title="편집 노트"),
        "kind": "note",
        "sources": [{"label": "출처", "url": "https://example.com"}],
    }
    with sessions.begin() as session:
        for document in (guide, story, note):
            _publish(session, document)
        content_store.save_draft(session, _guide("1", title="비공개 수정"), expected_version=2)
        content_store.save_draft(session, _guide("2", title="비공개 초안"), expected_version=0)
        revisions = content_store.editorial_revisions
        session.execute(revisions.update().values(created_at=datetime(2026, 12, 8, 5, tzinfo=UTC)))
        session.execute(
            revisions.update()
            .where(revisions.c.kind == "story")
            .values(created_at=datetime(2026, 12, 15, 15, 30, tzinfo=UTC))
        )
        session.execute(
            revisions.update()
            .where(revisions.c.kind == "guide", revisions.c.revision == 1)
            .values(created_at=datetime(2026, 12, 15, 14, 30, tzinfo=UTC))
        )
        session.execute(
            revisions.update()
            .where(revisions.c.kind == "guide", revisions.c.revision == 2)
            .values(created_at=datetime(2026, 12, 16, 15, 30, tzinfo=UTC))
        )
    statements.clear()

    reader = EditorialReader(sessions)
    entries = reader.catalog()
    assert len(statements) == 1
    assert [(item.kind, item.title, item.published_date) for item in entries] == [
        ("story", "마필 이야기", "2026-12-16"),
        ("guide", "가이드", "2026-12-15"),
        ("note", "편집 노트", "2026-12-08"),
    ]
    assert (entries[0].horse_name, entries[0].horse_id, entries[0].video_id) == (
        "이야기 마필",
        "000123",
        "abcd_efgh-i",
    )
    assert entries[1].revision == 1
    assert reader.document("guide", "2") is None
    assert len(statements) == 1
    detail = reader.document("guide", "1")
    assert detail["title"] == guide["title"]
    detail["blocks"][0]["text"] = "클라이언트 수정"
    assert reader.document("guide", "1")["blocks"] == guide["blocks"]
    assert len(statements) == 2


def test_detail_join_checks_catalog_revision_and_unpublish_expires_with_catalog(
    sessions, clock, statements
):
    with sessions.begin() as session:
        _publish(session, _guide())
        content_store.save_draft(session, _guide(title="두 번째 버전"), expected_version=2)
    reader = EditorialReader(sessions)
    assert reader.catalog()[0].revision == 1
    with sessions.begin() as session:
        content_store.publish(session, "guide", "1", revision=2, expected_version=3)

    assert reader.document("guide", "1") is None
    assert reader.catalog()[0].revision == 1
    clock[0] += 20
    assert reader.catalog()[0].revision == 2
    statements.clear()
    assert reader.document("guide", "1", expected_revision=1) is None
    assert len(statements) == 0
    clock[0] += 19
    assert reader.document("guide", "1", expected_revision=2)["title"] == "두 번째 버전"
    with sessions.begin() as session:
        content_store.unpublish(session, "guide", "1", expected_version=4)

    statements.clear()
    clock[0] += 1
    assert reader.document("guide", "1") is None
    assert reader.catalog() == ()
    assert len(statements) == 1


def test_unknown_keys_do_not_query_details_and_concurrent_reads_share_queries(sessions, statements):
    with sessions.begin() as session:
        _publish(session, _guide())
    statements.clear()
    reader = EditorialReader(sessions)
    begin = Barrier(8)

    def detail():
        begin.wait(timeout=5)
        return reader.document("guide", "1")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = [pool.submit(detail) for _ in range(8)]
        assert all(future.result(timeout=5)["title"] == "가이드" for future in results)
    for slug in map(str, range(2, 1002)):
        assert reader.document("guide", slug) is None
    assert len(statements) == 2


def test_unsafe_summary_and_invalid_or_oversized_detail_are_rejected(sessions, editorial_logs):
    unsafe_summary = _guide(title="<script>unsafe title")
    bad_block = _guide("2")
    bad_block["blocks"] = [{"type": "image", "url": "javascript:unsafe body", "alt": "설명"}]
    too_large = _guide("3")
    too_large["blocks"] = [{"type": "paragraph", "text": "x" * (MAX_CONTENT_BYTES * 3)}]
    wrong_type = _guide("4")
    wrong_type["video"] = {"video_id": 12345678901}
    with sessions.begin() as session:
        for document in (unsafe_summary, bad_block, too_large, wrong_type):
            _publish(session, document)

    reader = EditorialReader(sessions)
    assert {item.slug for item in reader.catalog()} == {"2", "3"}
    assert all(reader.document("guide", slug) is None for slug in ("1", "2", "3", "4"))
    assert "catalog skipped invalid summaries" in editorial_logs.text
    assert "document validation failed" in editorial_logs.text
    assert "unsafe title" not in editorial_logs.text
    assert "unsafe body" not in editorial_logs.text


def test_catalog_failure_expires_previous_public_data_and_is_cached(
    sessions, clock, editorial_logs
):
    with sessions.begin() as session:
        _publish(session, _guide())
    calls = 0
    failed = False

    def factory():
        nonlocal calls
        calls += 1
        if failed:
            raise RuntimeError("private connection detail")
        return sessions()

    reader = EditorialReader(factory)
    assert reader.document("guide", "1")["title"] == "가이드"
    failed = True
    clock[0] += 20
    assert reader.catalog() == ()
    assert reader.document("guide", "1") is None
    assert calls == 3
    assert "catalog query failed" in editorial_logs.text
    assert "private connection detail" not in editorial_logs.text


def test_catalog_row_limit_preserves_permalinks_for_older_public_items(sessions, statements):
    with sessions.begin() as session:
        slugs = [str(index) for index in range(1, 512)]
        session.execute(
            content_store.editorial_revisions.insert(),
            [
                {"kind": "guide", "slug": slug, "revision": 1, "document": _guide(slug)}
                for slug in slugs
            ],
        )
        session.execute(
            content_store.editorial_heads.insert(),
            [
                {
                    "kind": "guide",
                    "slug": slug,
                    "latest_revision": 1,
                    "published_revision": 1,
                    "version": 2,
                }
                for slug in slugs
            ],
        )
    statements.clear()
    reader = EditorialReader(sessions)
    items = reader.catalog()
    assert len(items) == 500
    outside = set(slugs) - {item.slug for item in items}
    assert all(reader.document("guide", slug) is None for slug in outside)
    assert len(statements) == 1
    slug = next(iter(outside))
    item = reader.catalog(detail=("guide", slug))[-1]
    assert item.slug == slug
    assert reader.document("guide", slug, expected_revision=item.revision)["slug"] == slug
    assert len(reader.catalog()) == 500
    assert reader.document("guide", slug, expected_revision=2) is None


def test_postgresql_read_statements_use_only_granted_columns():
    dialect = postgresql.dialect()
    catalog = str(editorial_reader._CATALOG.compile(dialect=dialect))
    detail = str(editorial_reader._DETAIL_POSTGRES.compile(dialect=dialect))
    for sql in (catalog, detail):
        assert sql.startswith("SELECT ")
        assert "editorial_heads.published_revision = editorial_revisions.revision" in sql
        assert "editorial_heads.latest_revision" not in sql
        assert "editorial_heads.updated_at" not in sql
        assert "editorial_heads.version" not in sql
    assert "editorial_revisions.created_at" in catalog
    assert "SELECT editorial_revisions.document" not in catalog
    assert "->" in catalog
    assert "LIMIT" in catalog
    assert "octet_length" in detail

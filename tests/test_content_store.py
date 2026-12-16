from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from horse_racing.content_store import (
    ContentConflict,
    get_published,
    get_revision,
    metadata,
    publish,
    save_draft,
    status,
    unpublish,
)
from horse_racing.db.engine import create_engine_for_url


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'editorial.sqlite3'}")
    metadata.create_all(engine)
    yield sessionmaker(engine)
    engine.dispose()


@pytest.fixture
def initial():
    return {
        "kind": "guide",
        "slug": "1",
        "title": "경주 읽기",
        "blocks": [{"text": "첫 번째 글입니다."}],
    }


def test_draft_history_publish_restore_and_unpublish(sessions, initial):
    revised = {**initial, "title": "경주 흐름 읽기"}
    with sessions.begin() as session:
        assert status(session, "guide", "1") is None
        assert get_revision(session, "guide", "1", 1) is None
        assert get_published(session, "guide", "1") is None
        assert save_draft(session, initial, expected_version=0) == {
            "latest_revision": 1,
            "published_revision": None,
            "version": 1,
        }
        assert get_revision(session, "guide", "1", 1) == initial
        assert get_published(session, "guide", "1") is None
        assert publish(session, "guide", "1", revision=1, expected_version=1) == {
            "latest_revision": 1,
            "published_revision": 1,
            "version": 2,
        }

    with sessions.begin() as session:
        assert save_draft(session, revised, expected_version=2) == {
            "latest_revision": 2,
            "published_revision": 1,
            "version": 3,
        }
        assert get_published(session, "guide", "1") == initial
        assert publish(session, "guide", "1", revision=2, expected_version=3) == {
            "latest_revision": 2,
            "published_revision": 2,
            "version": 4,
        }
        assert get_published(session, "guide", "1") == revised
        assert publish(session, "guide", "1", revision=1, expected_version=4) == {
            "latest_revision": 2,
            "published_revision": 1,
            "version": 5,
        }
        assert get_published(session, "guide", "1") == initial
        assert unpublish(session, "guide", "1", expected_version=5) == {
            "latest_revision": 2,
            "published_revision": None,
            "version": 6,
        }
        assert get_published(session, "guide", "1") is None
        assert get_revision(session, "guide", "1", 1) == initial
        assert get_revision(session, "guide", "1", 2) == revised


def test_duplicate_draft_and_publication_no_ops(sessions, initial):
    with sessions.begin() as session:
        first = save_draft(session, initial, expected_version=0)
        assert save_draft(session, initial, expected_version=0) == first
        assert save_draft(session, initial, expected_version=1) == first
        assert unpublish(session, "guide", "1", expected_version=1) == first
        published = publish(session, "guide", "1", revision=1, expected_version=1)
        assert publish(session, "guide", "1", revision=1, expected_version=2) == published
        assert get_revision(session, "guide", "1", 2) is None


def test_stale_writes_fail_and_revision_is_scoped_to_identity(sessions, initial):
    with sessions.begin() as session:
        with pytest.raises(ContentConflict, match="expected version"):
            save_draft(session, initial, expected_version=1)
        first = save_draft(session, initial, expected_version=0)
        note = {**initial, "kind": "note"}
        save_draft(session, note, expected_version=0)
        save_draft(session, {**note, "title": "수정"}, expected_version=1)

        with pytest.raises(ContentConflict, match="expected version"):
            save_draft(session, {**initial, "title": "이전 화면의 수정"}, expected_version=0)
        with pytest.raises(ContentConflict, match="expected version"):
            publish(session, "guide", "1", revision=1, expected_version=0)
        with pytest.raises(ContentConflict, match="expected version"):
            unpublish(session, "guide", "1", expected_version=0)
        with pytest.raises(ContentConflict, match="no revision 2"):
            publish(session, "guide", "1", revision=2, expected_version=1)
        assert status(session, "guide", "1") == first
        assert get_revision(session, "guide", "1", 2) is None
        assert get_revision(session, "note", "1", 1) == note


def test_caller_controls_commit_and_rollback(sessions, initial):
    with sessions() as writer:
        save_draft(writer, initial, expected_version=0)
        publish(writer, "guide", "1", revision=1, expected_version=1)
        with sessions() as reader:
            assert status(reader, "guide", "1") is None
        writer.rollback()

    with sessions() as reader:
        assert status(reader, "guide", "1") is None
        assert get_revision(reader, "guide", "1", 1) is None


def test_failed_head_update_rolls_back_the_new_revision(sessions, initial):
    with sessions.begin() as session:
        save_draft(session, initial, expected_version=0)
        session.execute(
            text(
                "CREATE TRIGGER reject_head_update BEFORE UPDATE ON editorial_heads "
                "BEGIN SELECT RAISE(ABORT, 'rejected update'); END"
            )
        )
        with pytest.raises(IntegrityError, match="rejected update"):
            save_draft(session, {**initial, "title": "수정"}, expected_version=1)

    with sessions() as reader:
        assert get_revision(reader, "guide", "1", 1) == initial
        assert get_revision(reader, "guide", "1", 2) is None


def test_competing_drafts_use_the_same_expected_version(sessions, initial):
    with sessions.begin() as session:
        save_draft(session, initial, expected_version=0)

    ready = Barrier(2)

    def edit(title):
        document = {**initial, "title": title}
        with sessions.begin() as session:
            ready.wait(timeout=5)
            try:
                save_draft(session, document, expected_version=1)
            except ContentConflict:
                return None
        return document

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["수정 하나", "수정 둘"]))
    assert results.count(None) == 1
    winner = next(result for result in results if result is not None)

    with sessions() as reader:
        assert status(reader, "guide", "1") == {
            "latest_revision": 2,
            "published_revision": None,
            "version": 2,
        }
        assert get_revision(reader, "guide", "1", 2) == winner
        assert get_revision(reader, "guide", "1", 3) is None

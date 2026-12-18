from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Barrier

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from horse_racing.web import member_policy, member_store
from horse_racing.web.member_store import MemberStore, create_test_schema

SUBJECT = sha256(b"google-subject-fixture").hexdigest()
OTHER = sha256(b"other-google-subject-fixture").hexdigest()
SESSION = sha256(b"member-cookie-fixture").hexdigest()
SECOND_SESSION = sha256(b"second-member-cookie-fixture").hexdigest()
STATE = sha256(b"member-oauth-state-fixture").hexdigest()
BROWSER = sha256(b"browser-nonce-fixture").hexdigest()
SLUG = "2026-12-18-busan-8r"


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'members.sqlite'}")
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def store(database):
    create_test_schema(database)
    return MemberStore(database)


@pytest.fixture
def advance(monkeypatch):
    start = datetime(2026, 12, 18, tzinfo=UTC)
    monkeypatch.setattr(member_store, "_utcnow", lambda: start)

    def advance_by(**delta):
        monkeypatch.setattr(member_store, "_utcnow", lambda: start + timedelta(**delta))

    return advance_by


def parallel(first, second):
    started = Barrier(2, timeout=5)

    def run(action):
        started.wait()
        return action()

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(run, action) for action in (first, second)]
        return [request.result(timeout=10) for request in requests]


def test_explicit_sqlite_schema_only(database):
    MemberStore(database)
    assert inspect(database).get_table_names() == []
    with pytest.raises(ValueError, match="SQLite"):
        create_test_schema(create_engine("postgresql+psycopg://invalid.invalid/db"))


@pytest.mark.parametrize("slug", [SLUG, ""])
def test_flow_is_browser_bound_and_consumed_once(store, slug):
    store.create_flow(state_hash=STATE, browser_hash=BROWSER, slug=slug)
    assert store.consume_flow(state_hash=STATE, browser_hash=OTHER) is None

    def consume():
        return store.consume_flow(state_hash=STATE, browser_hash=BROWSER)

    results = parallel(consume, consume)
    assert results.count(slug) == 1
    assert results.count(None) == 1


def test_store_rejects_persisting_plain_credentials(store):
    with pytest.raises(ValueError, match="digest"):
        store.sign_in(subject_hash="raw Google sub", session_hash=SESSION, previous_hash="")
    with pytest.raises(ValueError, match="digest"):
        store.sign_in_existing(
            subject_hash="raw Google sub", session_hash=SESSION, previous_hash="",
        )
    with pytest.raises(ValueError, match="flow"):
        store.create_flow(state_hash="raw-state", browser_hash=BROWSER, slug=SLUG)
    with pytest.raises(ValueError, match="flow"):
        store.create_flow(state_hash=STATE, browser_hash=BROWSER, slug="https://not-a-slug.com")


def test_expired_flow_and_session_are_unusable_then_pruned(store, advance):
    store.create_flow(state_hash=STATE, browser_hash=BROWSER, slug=SLUG)
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    advance(minutes=10)
    assert store.consume_flow(state_hash=STATE, browser_hash=BROWSER) is None
    assert store.get(SESSION).entitlements == frozenset({"free_member"})
    assert store.prune() == (1, 0)
    advance(days=7)
    assert store.get(SESSION) is None
    assert not store.consume_signup(SESSION)
    assert not store.logout(SESSION)
    assert store.prune() == (0, 1)
    assert store.prune() == (0, 0)


def test_sign_in_rotates_browser_session_and_logs_out_idempotently(store):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    assert store.sign_in(subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash=SESSION)
    assert store.get(SESSION) is None
    assert store.get(SECOND_SESSION) is not None
    assert store.logout(SECOND_SESSION)
    assert not store.logout(SECOND_SESSION)
    assert store.get(SECOND_SESSION) is None


def test_first_sign_in_is_unique_under_concurrency(store, database):
    assert parallel(
        lambda: store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash=""),
        lambda: store.sign_in(subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=""),
    ) == [True, True]
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 1
    results = parallel(
        lambda: store.consume_signup(SESSION),
        lambda: store.consume_signup(SECOND_SESSION),
    )
    assert sorted(results) == [False, True]
    assert not store.consume_signup(SESSION)
    assert not store.consume_signup(SECOND_SESSION)


def test_sign_in_preserves_first_consent_per_policy_version(store, database, advance, monkeypatch):
    original_privacy_version = member_policy.PRIVACY_VERSION
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    advance(minutes=1)
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION)

    advance(minutes=2)
    new_privacy_version = f"{original_privacy_version}-revised"
    monkeypatch.setattr(member_policy, "PRIVACY_VERSION", new_privacy_version)
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash=SECOND_SESSION)

    with database.connect() as connection:
        records = connection.execute(text(
            "SELECT terms_version, privacy_version, age_version, accepted_at "
            "FROM policy_consents ORDER BY accepted_at"
        )).all()
    assert [record[:3] for record in records] == [
        (member_policy.TERMS_VERSION, original_privacy_version, member_policy.AGE_VERSION),
        (member_policy.TERMS_VERSION, new_privacy_version, member_policy.AGE_VERSION),
    ]
    accepted_at = [datetime.fromisoformat(record.accepted_at) for record in records]
    assert [value.replace(tzinfo=UTC) for value in accepted_at] == [
        datetime(2026, 12, 18, tzinfo=UTC),
        datetime(2026, 12, 18, 0, 2, tzinfo=UTC),
    ]


def test_existing_sign_in_rotates_session_without_new_consent(store, database, advance):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    with database.connect() as connection:
        consents = connection.execute(text("SELECT * FROM policy_consents")).all()

    advance(days=1)
    assert store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert store.get(SESSION) is None
    assert store.get(SECOND_SESSION).entitlements == frozenset({"free_member"})
    assert store.can_withdraw(SECOND_SESSION)
    assert not store.consume_signup(SECOND_SESSION)
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
        assert connection.execute(text("SELECT * FROM policy_consents")).all() == consents


def test_existing_sign_in_leaves_unknown_account_and_previous_session_alone(store, database):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    assert not store.sign_in_existing(
        subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert store.get(SESSION) is not None
    assert store.get(SECOND_SESSION) is None
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 1


@pytest.mark.parametrize("changed_version", ["TERMS_VERSION", "PRIVACY_VERSION", "AGE_VERSION"])
def test_existing_sign_in_requires_current_versions(store, database, monkeypatch, changed_version):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    monkeypatch.setattr(member_policy, changed_version, "revised")
    assert store.sign_in(subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash="")
    new_session = sha256(b"new-member-cookie-fixture").hexdigest()
    assert not store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=new_session, previous_hash=SESSION,
    )
    assert store.get(SESSION) is not None
    assert store.get(new_session) is None
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 2

    assert store.sign_in(subject_hash=SUBJECT, session_hash=new_session, previous_hash=SESSION)
    assert store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=SESSION, previous_hash=new_session,
    )


def test_reauthentication_does_not_record_new_consent(store, database):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    # Existing accounts created before consent tracking have no evidence yet.
    with database.begin() as connection:
        connection.execute(text("DELETE FROM policy_consents"))
    assert not store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert store.reauthenticate(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 0
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash=SECOND_SESSION)
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 1


def test_failed_consent_insert_rolls_back_sign_in(store, database, monkeypatch):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    monkeypatch.setattr(member_policy, "AGE_VERSION", "")

    with pytest.raises(IntegrityError):
        store.sign_in(subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION)
    assert store.get(SESSION) is not None
    assert store.get(SECOND_SESSION) is None

    with pytest.raises(IntegrityError):
        store.sign_in(subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash="")
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 1


def test_pending_signup_can_be_claimed_by_only_one_request(store):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    assert sorted(parallel(
        lambda: store.consume_signup(SESSION),
        lambda: store.consume_signup(SESSION),
    )) == [False, True]


@pytest.mark.parametrize("sign_in_method", ["sign_in", "sign_in_existing"])
def test_failed_rotation_preserves_previous_session(store, sign_in_method):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    assert store.sign_in(subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash="")
    with pytest.raises(IntegrityError):
        getattr(store, sign_in_method)(
            subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
        )
    assert store.get(SESSION) is not None
    assert store.get(SECOND_SESSION) is not None


def test_inactive_account_cannot_sign_in_read_or_withdraw(store, database):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    with database.begin() as connection:
        connection.execute(text("UPDATE accounts SET active = FALSE"))
    assert store.get(SESSION) is None
    assert not store.can_withdraw(SESSION)
    assert not store.withdraw(SESSION)
    assert not store.consume_signup(SESSION)
    assert not store.sign_in(subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash="")
    assert not store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash="",
    )
    assert not store.reauthenticate(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )


def test_reauthentication_requires_same_active_session_and_renews_withdrawal(store, advance):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    advance(minutes=10)
    assert not store.can_withdraw(SESSION)
    assert not store.withdraw(SESSION)
    assert not store.reauthenticate(
        subject_hash=OTHER, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert store.get(SESSION) is not None
    assert store.reauthenticate(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert not store.reauthenticate(
        subject_hash=SUBJECT, session_hash=SESSION, previous_hash=SESSION,
    )
    assert store.get(SESSION) is None
    assert not store.consume_signup(SECOND_SESSION)
    assert store.can_withdraw(SECOND_SESSION)
    assert store.withdraw(SECOND_SESSION)


def test_reauthentication_rejects_expired_session(store, advance):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    advance(days=7)
    assert not store.reauthenticate(
        subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash=SESSION,
    )
    assert store.get(SECOND_SESSION) is None


def test_withdrawal_atomically_removes_account_and_every_session(store, database, advance):
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SESSION, previous_hash="")
    advance(minutes=9)
    assert store.sign_in(subject_hash=SUBJECT, session_hash=SECOND_SESSION, previous_hash="")
    assert store.can_withdraw(SESSION)
    assert sorted(parallel(
        lambda: store.withdraw(SESSION),
        lambda: store.withdraw(SECOND_SESSION),
    )) == [False, True]
    assert store.get(SESSION) is None
    assert store.get(SECOND_SESSION) is None
    assert not store.sign_in_existing(
        subject_hash=SUBJECT, session_hash=SESSION, previous_hash="",
    )
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM accounts")) == 0
        assert connection.scalar(text("SELECT count(*) FROM sessions")) == 0
        assert connection.scalar(text("SELECT count(*) FROM policy_consents")) == 0

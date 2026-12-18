"""Shared server-side state for the Mapilog member login and sessions."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    MetaData,
    String,
    Table,
    Uuid,
    delete,
    event,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from horse_racing.web import member_policy
from horse_racing.web.member_access import MemberSession

SCHEMA = "mapilog_members"
FLOW_LIFETIME = timedelta(minutes=10)
SESSION_LIFETIME = timedelta(days=7)
WITHDRAWAL_WINDOW = timedelta(minutes=10)
_HEX_DIGEST = re.compile(r"[0-9a-f]{64}")
_SLUG = re.compile(r"[a-z0-9-]{0,128}")
_FREE_MEMBER = MemberSession(frozenset({"free_member"}))

_metadata = MetaData(schema=SCHEMA)
_accounts = Table(
    "accounts", _metadata,
    Column("id", Uuid, primary_key=True),
    Column("subject_hash", String(64), nullable=False, unique=True),
    Column("active", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
_policy_consents = Table(
    "policy_consents", _metadata,
    Column("account_id", Uuid, ForeignKey(f"{SCHEMA}.accounts.id", ondelete="CASCADE"),
           primary_key=True),
    Column("terms_version", String, primary_key=True),
    Column("privacy_version", String, primary_key=True),
    Column("age_version", String, primary_key=True),
    Column("accepted_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("terms_version <> '' AND privacy_version <> '' AND age_version <> ''"),
)
_sessions = Table(
    "sessions", _metadata,
    Column("session_hash", String(64), primary_key=True),
    Column("account_id", Uuid, ForeignKey(f"{SCHEMA}.accounts.id", ondelete="CASCADE"),
           nullable=False, index=True),
    Column("signed_in_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("signup_pending", Boolean, nullable=False),
)
_flows = Table(
    "login_flows", _metadata,
    Column("state_hash", String(64), primary_key=True),
    Column("browser_hash", String(64), nullable=False),
    Column("slug", String(128), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _valid_hash(value: str) -> bool:
    return bool(_HEX_DIGEST.fullmatch(value))


def _active_session(session_hash: str, now: datetime):
    return _sessions.c.session_hash == session_hash, _sessions.c.expires_at > now


def _active_account_id():
    return select(_accounts.c.id).where(_accounts.c.active.is_(True))


def _sqlite_foreign_keys(dbapi_connection, _record, _proxy) -> None:
    dbapi_connection.execute("PRAGMA foreign_keys = ON")


def create_test_schema(engine: Engine) -> None:
    """Create the schema on an isolated SQLite engine for tests."""
    if engine.dialect.name != "sqlite":
        raise ValueError("The test schema requires an SQLite engine")
    if not event.contains(engine, "checkout", _sqlite_foreign_keys):
        event.listen(engine, "checkout", _sqlite_foreign_keys)
    _metadata.create_all(engine.execution_options(schema_translate_map={SCHEMA: None}))


class MemberStore:
    def __init__(self, engine: Engine) -> None:
        self._sqlite = engine.dialect.name == "sqlite"
        if self._sqlite:
            self._engine = engine.execution_options(schema_translate_map={SCHEMA: None})
        elif engine.dialect.name == "postgresql":
            # Account mutations re-read after obtaining the transaction lock.
            self._engine = engine.execution_options(isolation_level="READ COMMITTED")
        else:
            raise ValueError("MemberStore requires a PostgreSQL or SQLite engine")

    @contextmanager
    def _account_write(self) -> Iterator[Connection]:
        with self._engine.begin() as connection:
            if self._sqlite:
                # SQLite cannot upgrade a deferred read during a concurrent write.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            yield connection

    def _lock_account(self, connection: Connection, subject_hash: str) -> None:
        if self._sqlite:
            return
        lock = sha256(b"mapilog_members:account:" + subject_hash.encode("ascii")).digest()
        key = int.from_bytes(lock[:8], "big", signed=True)
        connection.execute(select(func.pg_catalog.pg_advisory_xact_lock(key)))

    def create_flow(self, *, state_hash: str, browser_hash: str, slug: str) -> None:
        if not (_valid_hash(state_hash) and _valid_hash(browser_hash) and _SLUG.fullmatch(slug)):
            raise ValueError("Invalid member login flow")
        with self._engine.begin() as connection:
            connection.execute(insert(_flows).values(
                state_hash=state_hash, browser_hash=browser_hash, slug=slug,
                expires_at=_utcnow() + FLOW_LIFETIME,
            ))

    def consume_flow(self, *, state_hash: str, browser_hash: str) -> str | None:
        if not (_valid_hash(state_hash) and _valid_hash(browser_hash)):
            return None
        with self._engine.begin() as connection:
            return connection.scalar(delete(_flows).where(
                _flows.c.state_hash == state_hash,
                _flows.c.browser_hash == browser_hash,
                _flows.c.expires_at > _utcnow(),
            ).returning(_flows.c.slug))

    def sign_in_existing(self, *, subject_hash: str, session_hash: str, previous_hash: str) -> bool:
        """Open a session for an active account with the current policy consents."""
        if not (_valid_hash(subject_hash) and _valid_hash(session_hash)):
            raise ValueError("Invalid member sign-in digest")
        with self._account_write() as connection:
            account_query = _active_account_id().where(_accounts.c.subject_hash == subject_hash)
            account_id = connection.scalar(account_query)
            if account_id is None:
                return False
            self._lock_account(connection, subject_hash)
            if connection.scalar(account_query) != account_id:
                return False

            terms_version = member_policy.TERMS_VERSION
            privacy_version = member_policy.PRIVACY_VERSION
            age_version = member_policy.AGE_VERSION
            if self._sqlite:
                consent = select(_policy_consents.c.account_id).where(
                    _policy_consents.c.account_id == account_id,
                    _policy_consents.c.terms_version == terms_version,
                    _policy_consents.c.privacy_version == privacy_version,
                    _policy_consents.c.age_version == age_version,
                ).exists()
            else:
                consent = func.mapilog_members.has_policy_consent(
                    account_id, terms_version, privacy_version, age_version,
                )
            if not connection.scalar(select(consent)):
                return False

            self._replace_browser_session(
                connection, session_hash, account_id, _utcnow(), previous_hash,
                signup_pending=False,
            )
        return True

    def sign_in(self, *, subject_hash: str, session_hash: str, previous_hash: str) -> bool:
        """Open a session after the caller verifies sign-in and required consents."""
        if not (_valid_hash(subject_hash) and _valid_hash(session_hash)):
            raise ValueError("Invalid member sign-in digest")
        with self._account_write() as connection:
            account_query = select(_accounts.c.id, _accounts.c.active).where(
                _accounts.c.subject_hash == subject_hash,
            )
            observed = connection.execute(account_query).one_or_none()
            self._lock_account(connection, subject_hash)
            account = connection.execute(account_query).one_or_none()
            if observed is not None and (account is None or observed.id != account.id):
                # A concurrent withdrawal removed the account this sign-in observed.
                return False
            if account is not None and not account.active:
                return False

            now = _utcnow()
            new_account = account is None
            account_id = uuid4() if new_account else account.id
            if new_account:
                connection.execute(insert(_accounts).values(
                    id=account_id, subject_hash=subject_hash, active=True, created_at=now,
                ))
            self._replace_browser_session(
                connection, session_hash, account_id, now, previous_hash,
                signup_pending=new_account,
            )
            insert_consent = sqlite_insert if self._sqlite else postgres_insert
            # Omitting the conflict target lets the app write without SELECT privileges.
            connection.execute(insert_consent(_policy_consents).values(
                account_id=account_id,
                terms_version=member_policy.TERMS_VERSION,
                privacy_version=member_policy.PRIVACY_VERSION,
                age_version=member_policy.AGE_VERSION,
                accepted_at=now,
            ).on_conflict_do_nothing())
        return True

    def _replace_browser_session(
        self, connection: Connection, session_hash: str, account_id: UUID, now: datetime,
        previous_hash: str, *, signup_pending: bool,
    ) -> None:
        if _valid_hash(previous_hash):
            connection.execute(delete(_sessions).where(
                _sessions.c.session_hash == previous_hash,
            ))
        self._insert_session(connection, session_hash, account_id, now, signup_pending)

    @staticmethod
    def _insert_session(
        connection: Connection, session_hash: str, account_id: UUID, now: datetime,
        signup_pending: bool,
    ) -> None:
        connection.execute(insert(_sessions).values(
            session_hash=session_hash, account_id=account_id, signed_in_at=now,
            expires_at=now + SESSION_LIFETIME, signup_pending=signup_pending,
        ))

    def reauthenticate(self, *, subject_hash: str, session_hash: str, previous_hash: str) -> bool:
        if not all(_valid_hash(value) for value in (subject_hash, session_hash, previous_hash)):
            return False
        with self._account_write() as connection:
            self._lock_account(connection, subject_hash)
            now = _utcnow()
            member = _active_account_id().where(_accounts.c.subject_hash == subject_hash)
            account_id = connection.scalar(delete(_sessions).where(
                *_active_session(previous_hash, now),
                _sessions.c.account_id.in_(member),
            ).returning(_sessions.c.account_id))
            if account_id is None:
                return False
            self._insert_session(connection, session_hash, account_id, now, False)
        return True

    def get(self, session_hash: str) -> MemberSession | None:
        if not _valid_hash(session_hash):
            return None
        with self._engine.connect() as connection:
            active = connection.scalar(select(_sessions.c.session_hash).where(
                *_active_session(session_hash, _utcnow()),
                _sessions.c.account_id.in_(_active_account_id()),
            ))
        return _FREE_MEMBER if active is not None else None

    def logout(self, session_hash: str) -> bool:
        if not _valid_hash(session_hash):
            return False
        with self._engine.begin() as connection:
            deleted = connection.scalar(delete(_sessions).where(
                *_active_session(session_hash, _utcnow()),
            ).returning(_sessions.c.session_hash))
        return deleted is not None

    @staticmethod
    def _withdrawal_session(session_hash: str, now: datetime):
        return (*_active_session(session_hash, now),
                _sessions.c.signed_in_at > now - WITHDRAWAL_WINDOW,
                _sessions.c.account_id.in_(_active_account_id()))

    def can_withdraw(self, session_hash: str) -> bool:
        if not _valid_hash(session_hash):
            return False
        with self._engine.connect() as connection:
            recent = connection.scalar(select(_sessions.c.session_hash).where(
                *self._withdrawal_session(session_hash, _utcnow()),
            ))
        return recent is not None

    def withdraw(self, session_hash: str) -> bool:
        if not _valid_hash(session_hash):
            return False
        with self._account_write() as connection:
            subject = connection.scalar(select(_accounts.c.subject_hash).join(_sessions).where(
                *self._withdrawal_session(session_hash, _utcnow()),
            ))
            if subject is None:
                return False
            self._lock_account(connection, subject)
            # Claim the exact authorizing session so a concurrent logout or
            # reauthentication cannot authorize a withdrawal with a stale cookie.
            account_id = connection.scalar(delete(_sessions).where(
                *self._withdrawal_session(session_hash, _utcnow()),
            ).returning(_sessions.c.account_id))
            if account_id is None:
                return False
            connection.execute(delete(_accounts).where(_accounts.c.id == account_id))
        return True

    def consume_signup(self, session_hash: str) -> bool:
        if not _valid_hash(session_hash):
            return False
        with self._engine.begin() as connection:
            consumed = connection.scalar(update(_sessions).where(
                *_active_session(session_hash, _utcnow()),
                _sessions.c.account_id.in_(_active_account_id()),
                _sessions.c.signup_pending.is_(True),
            ).values(signup_pending=False).returning(_sessions.c.session_hash))
        return consumed is not None

    def prune(self) -> tuple[int, int]:
        """Delete expired login flows and sessions, returning their counts in that order."""
        now = _utcnow()
        with self._engine.begin() as connection:
            flows = connection.execute(delete(_flows).where(_flows.c.expires_at <= now)).rowcount
            sessions = connection.execute(
                delete(_sessions).where(_sessions.c.expires_at <= now),
            ).rowcount
        return flows, sessions

"""Draft history and publication state for editorial content."""

from typing import TypedDict

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    Row,
    Table,
    Text,
    and_,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

metadata = MetaData()

editorial_revisions = Table(
    "editorial_revisions",
    metadata,
    Column("kind", Text, primary_key=True),
    Column("slug", Text, primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("document", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

editorial_heads = Table(
    "editorial_heads",
    metadata,
    Column("kind", Text, primary_key=True),
    Column("slug", Text, primary_key=True),
    Column("latest_revision", Integer, nullable=False),
    Column("published_revision", Integer),
    Column("version", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ("kind", "slug", "latest_revision"),
        ("editorial_revisions.kind", "editorial_revisions.slug", "editorial_revisions.revision"),
    ),
    ForeignKeyConstraint(
        ("kind", "slug", "published_revision"),
        ("editorial_revisions.kind", "editorial_revisions.slug", "editorial_revisions.revision"),
    ),
)

_HEAD_FIELDS = (
    editorial_heads.c.latest_revision,
    editorial_heads.c.published_revision,
    editorial_heads.c.version,
)


class ContentStatus(TypedDict):
    latest_revision: int
    published_revision: int | None
    version: int


class ContentConflict(ValueError):
    """The document or requested revision has changed or is unavailable."""


def _head_status(row: Row) -> ContentStatus:
    return {
        "latest_revision": row.latest_revision,
        "published_revision": row.published_revision,
        "version": row.version,
    }


def _version_conflict(kind: str, slug: str, expected_version: int) -> ContentConflict:
    return ContentConflict(f"{kind}/{slug} has changed since expected version {expected_version}.")


def status(session: Session, kind: str, slug: str) -> ContentStatus | None:
    row = session.execute(
        select(*_HEAD_FIELDS).where(
            editorial_heads.c.kind == kind,
            editorial_heads.c.slug == slug,
        )
    ).one_or_none()
    return _head_status(row) if row is not None else None


def get_revision(session: Session, kind: str, slug: str, revision: int) -> dict | None:
    return session.scalar(
        select(editorial_revisions.c.document).where(
            editorial_revisions.c.kind == kind,
            editorial_revisions.c.slug == slug,
            editorial_revisions.c.revision == revision,
        )
    )


def get_published(session: Session, kind: str, slug: str) -> dict | None:
    return session.scalar(
        select(editorial_revisions.c.document)
        .join(
            editorial_heads,
            and_(
                editorial_heads.c.kind == editorial_revisions.c.kind,
                editorial_heads.c.slug == editorial_revisions.c.slug,
                editorial_heads.c.published_revision == editorial_revisions.c.revision,
            ),
        )
        .where(editorial_heads.c.kind == kind, editorial_heads.c.slug == slug)
    )


def _update_head(
    session: Session, kind: str, slug: str, expected_version: int, **values: int | None
) -> ContentStatus:
    row = session.execute(
        editorial_heads.update()
        .where(
            editorial_heads.c.kind == kind,
            editorial_heads.c.slug == slug,
            editorial_heads.c.version == expected_version,
        )
        .values(**values, version=expected_version + 1, updated_at=func.now())
        .returning(*_HEAD_FIELDS)
    ).one_or_none()
    if row is None:
        raise _version_conflict(kind, slug, expected_version)
    return _head_status(row)


def save_draft(session: Session, document: dict, *, expected_version: int) -> ContentStatus:
    """Save a new revision or return the existing head for an identical retry."""
    kind, slug = document["kind"], document["slug"]
    connection = session.connection()
    is_sqlite = connection.dialect.name == "sqlite"
    if is_sqlite and not connection.connection.driver_connection.in_transaction:
        # Legacy sqlite3 transaction mode leaves a SAVEPOINT outside the caller's
        # transaction unless BEGIN precedes it. Take the write lock before reading.
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    current = status(session, kind, slug)
    if current is None:
        if expected_version != 0:
            raise _version_conflict(kind, slug, expected_version)
        revision = 1
    else:
        if get_revision(session, kind, slug, current["latest_revision"]) == document:
            return current
        if current["version"] != expected_version:
            raise _version_conflict(kind, slug, expected_version)
        revision = current["latest_revision"] + 1

    insert_revision = sqlite_insert if is_sqlite else postgresql_insert
    with connection.begin_nested():
        inserted = session.scalar(
            insert_revision(editorial_revisions)
            .values(kind=kind, slug=slug, revision=revision, document=document)
            .on_conflict_do_nothing(index_elements=["kind", "slug", "revision"])
            .returning(editorial_revisions.c.revision)
        )
        if inserted is None:
            # A concurrent save reserved this revision. Recheck the latest draft
            # so a retry of the winning request can return its committed state.
            current = status(session, kind, slug)
            if (
                current is not None
                and get_revision(session, kind, slug, current["latest_revision"]) == document
            ):
                return current
            raise _version_conflict(kind, slug, expected_version)

        if current is not None:
            return _update_head(session, kind, slug, expected_version, latest_revision=revision)

        row = session.execute(
            editorial_heads.insert()
            .values(kind=kind, slug=slug, latest_revision=revision, version=1)
            .returning(*_HEAD_FIELDS)
        ).one()
        return _head_status(row)


def _set_publication(
    session: Session, kind: str, slug: str, revision: int | None, expected_version: int
) -> ContentStatus:
    current = status(session, kind, slug)
    if current is None or current["version"] != expected_version:
        raise _version_conflict(kind, slug, expected_version)
    if current["published_revision"] == revision:
        return current
    if revision is not None and get_revision(session, kind, slug, revision) is None:
        raise ContentConflict(f"{kind}/{slug} has no revision {revision}.")
    return _update_head(session, kind, slug, expected_version, published_revision=revision)


def publish(
    session: Session, kind: str, slug: str, *, revision: int, expected_version: int
) -> ContentStatus:
    """Publish a saved revision, including an earlier one when restoring."""
    return _set_publication(session, kind, slug, revision, expected_version)


def unpublish(session: Session, kind: str, slug: str, *, expected_version: int) -> ContentStatus:
    """Clear the publication pointer while preserving the draft history."""
    return _set_publication(session, kind, slug, None, expected_version)

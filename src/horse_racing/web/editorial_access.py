"""Scope public editorial reads to the existing reader for one transaction."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from horse_racing.web.database import create_web_session_factory
from horse_racing.web.editorial_reader import EditorialReader


def configured_reader(session_factory: Callable[[], Session]) -> EditorialReader | None:
    local = os.getenv("MAPILOG_EDITORIAL_SQLITE_PATH")
    if local:
        path = Path(local).resolve(strict=True)
        if not path.is_file() or "?" in str(path):
            raise ValueError("Invalid editorial SQLite file")
        return EditorialReader(create_web_session_factory(f"sqlite:///{path}"))

    if os.getenv("MAPILOG_EDITORIAL_ENABLED", "0") != "1":
        return None

    ready_logged = False

    @contextmanager
    def reader_session() -> Iterator[Session]:
        nonlocal ready_logged
        with session_factory() as session:
            if session.get_bind().dialect.name != "postgresql":
                raise RuntimeError("Public editorial reads require PostgreSQL")
            # The web factory already begins a read-only transaction. SET LOCAL
            # is reset at rollback, before the connection returns to the pool.
            session.execute(text("SET LOCAL ROLE mapilog_content_reader"))
            session.execute(text("SET LOCAL search_path = pg_catalog, public"))
            session.execute(text("SET LOCAL statement_timeout = '2000ms'"))
            yield session
        # A successful empty catalog otherwise looks identical to static fallback.
        if not ready_logged:
            ready_logged = True
            print('{"event":"editorial_reader_ready"}', flush=True)

    return EditorialReader(reader_session)

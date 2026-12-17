"""Run the isolated, loopback-only Mapilog member beta preview."""

import argparse
import json
import logging
import os
import sqlite3
from contextlib import chdir, contextmanager
from datetime import datetime
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory
from threading import Lock
from time import time
from unittest.mock import patch

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.concurrency import run_in_threadpool

from horse_racing.db.base import Base
from horse_racing.db.models import Horse, Race, Racecourse, RaceEntry
from horse_racing.web.member_access import (
    MEMBER_HEADERS,
    MemberAccess,
    MemberSession,
    member_form,
    session_hash,
)
from horse_racing.web.member_content import read_json, validate_race_state
from horse_racing.web.member_files import FileEdition, roster

ORIGIN = "http://127.0.0.1:8765"
EXAMPLE_DIR = Path(__file__).resolve().parents[1] / "examples" / "member_beta_demo"
SESSION_COOKIE = "mapilog-preview-session"
LOGIN_COOKIE = "mapilog-preview-login"
RETRY_COOKIE = "mapilog-preview-retry"
SESSION_LIFETIME = 8 * 60 * 60
ACCOUNT = "preview-reader"
_LOG = logging.getLogger(__name__)


class PreviewSessions:
    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.lock = Lock()
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE account (name TEXT PRIMARY KEY);
            CREATE TABLE session (
                hash TEXT PRIMARY KEY,
                account TEXT NOT NULL REFERENCES account(name) ON DELETE CASCADE,
                expires_at REAL NOT NULL,
                signup_pending INTEGER NOT NULL
            );
            CREATE TABLE login_flow (hash TEXT PRIMARY KEY, expires_at REAL NOT NULL);
        """)

    def begin_login(self, nonce: str) -> None:
        now = time()
        with self.lock, self.db:
            self.db.execute("DELETE FROM login_flow WHERE expires_at <= ?", (now,))
            self.db.execute(
                "INSERT INTO login_flow VALUES (?, ?)", (session_hash(nonce), now + 600),
            )

    def end_login(self, nonce: str) -> bool:
        with self.lock, self.db:
            return self.db.execute("DELETE FROM login_flow WHERE hash = ? AND expires_at > ?",
                                   (session_hash(nonce), time())).rowcount == 1

    def sign_in(self, previous_token: str) -> str:
        token = token_urlsafe(32)
        now = time()
        with self.lock, self.db:
            self.db.execute("DELETE FROM session WHERE expires_at <= ? OR hash = ?",
                            (now, session_hash(previous_token)))
            created = self.db.execute(
                "INSERT OR IGNORE INTO account VALUES (?)", (ACCOUNT,),
            ).rowcount
            self.db.execute("INSERT INTO session VALUES (?, ?, ?, ?)",
                            (session_hash(token), ACCOUNT, now + SESSION_LIFETIME, created))
        return token

    def consume_signup(self, token: str) -> bool:
        with self.lock, self.db:
            return self.db.execute("""
                UPDATE session SET signup_pending = 0
                WHERE hash = ? AND expires_at > ? AND signup_pending = 1
            """, (session_hash(token), time())).rowcount == 1

    def get(self, session_id: str) -> MemberSession | None:
        with self.lock, self.db:
            row = self.db.execute("SELECT 1 FROM session WHERE hash = ? AND expires_at > ?",
                                  (session_id, time())).fetchone()
        return MemberSession(frozenset({"free_member"})) if row else None

    def logout(self, session_id: str) -> bool:
        with self.lock, self.db:
            return self.db.execute("DELETE FROM session WHERE hash = ? AND expires_at > ?",
                                   (session_id, time())).rowcount == 1

    def withdraw(self, session_id: str) -> bool:
        with self.lock, self.db:
            return self.db.execute("""
                DELETE FROM account WHERE name = (
                    SELECT account FROM session WHERE hash = ? AND expires_at > ?
                )
            """, (session_id, time())).rowcount == 1


class PreviewAccess(MemberAccess):
    def __init__(self, edition: FileEdition, sessions: PreviewSessions, mobile_view) -> None:
        super().__init__(
            articles=list(edition.articles.values()), is_ready=edition.is_ready,
            load_member_article=edition.load_member_article, sessions=sessions,
            origin=ORIGIN, session_cookie=SESSION_COOKIE, mobile_view=mobile_view, preview=True,
        )
        self.preview_sessions = sessions

    def page_context(self, request: Request, slug: str, token: str) -> dict:
        context = super().page_context(request, slug, token)
        if slug and request.cookies.get(RETRY_COOKIE) == slug:
            context["member_notice"] = "테스트 로그인을 완료하지 못했습니다. 다시 시도해 주세요."
        if token and request.url.path == f"/member/articles/{slug}":
            context["member_signed_up"] = self.preview_sessions.consume_signup(token)
        return context

    def install(self, app: FastAPI, templates: Jinja2Templates) -> None:
        super().install(app, templates)
        router = APIRouter(prefix="/member", include_in_schema=False)

        @router.get("/google-preview")
        def google_preview(request: Request, slug: str = "") -> Response:
            if slug not in self.articles:
                slug = ""
            return templates.TemplateResponse(
                request=request, name="member/login.html", headers=MEMBER_HEADERS,
                context={
                    **self.page_context(request, slug, ""),
                    "member_preview": False, "design_only": True, "reauth": False,
                    "action_url": "/member/google-preview",
                },
            )

        @router.get("/login")
        def login(request: Request, slug: str = "") -> Response:
            if slug not in self.articles:
                return RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)
            _, current = self.active_session(request)
            if current or not self.is_ready(slug):
                return RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)
            nonce = token_urlsafe(32)
            self.preview_sessions.begin_login(nonce)
            response = templates.TemplateResponse(
                request=request, name="member/login.html", headers=MEMBER_HEADERS,
                context={
                    **self.page_context(request, slug, nonce + ":" + slug),
                    "action_url": "/member/auth/preview",
                },
            )
            response.set_cookie(LOGIN_COOKIE, nonce, max_age=600, path="/member/auth/preview",
                                httponly=True, samesite="lax")
            return response

        @router.post("/auth/preview")
        async def finish_login(request: Request) -> Response:
            form = await member_form(request, origin=self.origin)
            slug = form.get("slug", "")
            response = RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)
            response.delete_cookie(LOGIN_COOKIE, path="/member/auth/preview", httponly=True,
                                   samesite="lax")
            nonce = request.cookies.get(LOGIN_COOKIE, "")
            valid_nonce = len(nonce) == 43 and nonce.isascii() and await run_in_threadpool(
                self.preview_sessions.end_login, nonce,
            )
            if (
                slug not in self.articles or not self.is_ready(slug)
                or form.get("account") != ACCOUNT or not valid_nonce
                or not self.verify_csrf(nonce + ":" + slug, form.get("csrf", ""))
            ):
                if slug in self.articles:
                    response.set_cookie(RETRY_COOKIE, slug, max_age=60, path="/member/articles",
                                        httponly=True, samesite="lax")
                return response
            token = await run_in_threadpool(
                self.preview_sessions.sign_in, request.cookies.get(SESSION_COOKIE, ""),
            )
            response.delete_cookie(RETRY_COOKIE, path="/member/articles", httponly=True,
                                   samesite="lax")
            response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_LIFETIME, path="/",
                                httponly=True, samesite="lax")
            return response

        app.include_router(router)


def _seed_example_race(session: Session, edition: FileEdition) -> None:
    slug = "2026-12-18-busan-8r"
    article = edition.articles[slug]
    directory = edition.directories[slug]
    state = validate_race_state(read_json(directory / "race_state.json"))
    names = read_json(directory / "runner_names.json")
    entries = roster(state)
    if (
        state["slug"] != slug or state["revision"] != article["revision"]
        or names.keys() != {horse_id for _, horse_id in entries}
    ):
        raise ValueError("미리보기 경주 원고와 출전 명단이 일치해야 합니다.")

    card = article["race"]
    scheduled_at = datetime.fromisoformat(f"{card['race_date']}T{card['start_time']}+09:00")
    race = Race(
        racecourse=Racecourse(kra_meet_code=3, code="BUSAN", name_ko="부산경남"),
        race_date_local=scheduled_at.date(),
        race_number=8,
        distance_m=card["distance_m"],
        grade=card.get("grade"),
        scheduled_at_ms=int(scheduled_at.timestamp() * 1000),
        field_size=len(entries),
        entries=[
            RaceEntry(
                horse_number=number,
                horse=Horse(kra_horse_id=horse_id, name_ko=names[horse_id]),
            )
            for number, horse_id in entries
        ],
    )
    session.add(race)


def local_google(client_file: Path):
    """Only accept a downloaded web client intended for this loopback callback."""
    from horse_racing.web.member_google import GoogleOIDC
    from horse_racing.web.member_runtime import LOCAL_SITE

    callback = LOCAL_SITE + "/member/auth/callback"
    try:
        path = client_file.expanduser().resolve(strict=True)
        if path.is_relative_to(Path(__file__).resolve().parents[1]):
            raise ValueError
        web = json.loads(path.read_text(encoding="utf-8"))["web"]
        if (
            web["project_id"] != "mapilog-auth-dev-509017"
            or web["redirect_uris"] != [callback]
            or web.get("javascript_origins", []) != []
            or not web["client_id"].endswith(".apps.googleusercontent.com")
        ):
            raise ValueError
        return GoogleOIDC(web["client_id"], web["client_secret"], callback)
    except (KeyError, AttributeError, OSError, TypeError, ValueError):
        raise ValueError(
            "저장소 밖에 둔 mapilog-auth-dev-509017 웹 클라이언트 JSON과 "
            f"콜백({callback})을 확인하세요."
        ) from None


@contextmanager
def preview_app(directory: Path = EXAMPLE_DIR, *, google=None):
    # app.py instantiates its normal application during import. A blank workdir
    # and a minimal environment also isolate that initialization from local secrets.
    directory = directory.resolve(strict=True)
    private_example = EXAMPLE_DIR.parent / "member_beta"
    seed_example = directory in (EXAMPLE_DIR.resolve(), private_example.resolve())
    safe_environment = {"HORSE_RACING_DATABASE_URL": "sqlite:///:memory:"}
    if seed_example:
        # The analysis loader also has an optional archive outside its session.
        safe_environment["HORSE_RACING_ANALYSIS_ARCHIVE_DB"] = "unused-analysis-archive.sqlite3"
    with (
        TemporaryDirectory() as workdir,
        chdir(workdir),
        patch.dict(os.environ, safe_environment, clear=True),
    ):
        from horse_racing.config import get_settings

        get_settings.cache_clear()
        from horse_racing.web.app import _is_mobile_request, create_app

        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        sessions = PreviewSessions() if google is None else None
        local_engine = None
        try:
            edition = FileEdition(directory, preview=True, reader=read_json)
            session_factory = sessionmaker(bind=engine)
            if seed_example:
                with session_factory.begin() as session:
                    _seed_example_race(session, edition)
            if sessions is not None:
                preview = PreviewAccess(edition, sessions, _is_mobile_request)
                host = "127.0.0.1:8765"
            else:
                from horse_racing.web.member_runtime import LOCAL_SITE, build_access
                from horse_racing.web.member_store import MemberStore, create_test_schema

                local_engine = create_engine("sqlite:///members.sqlite3", hide_parameters=True)
                create_test_schema(local_engine)
                preview = build_access(
                    store=MemberStore(local_engine), edition=edition, google=google,
                    secret=token_bytes(32), mobile_view=_is_mobile_request, origin=LOCAL_SITE,
                )
                host = "127.0.0.1:8766"
            app = create_app(session_factory, member_beta=preview)

            @app.middleware("http")
            async def local_only(request: Request, call_next) -> Response:
                if request.headers.getlist("host") != [host]:
                    return Response(status_code=400, headers=MEMBER_HEADERS)
                try:
                    response = await call_next(request)
                except Exception as error:
                    _LOG.error("Local beta preview request failed (%s)", type(error).__name__)
                    return Response(status_code=503, headers=MEMBER_HEADERS)
                response.headers["X-Robots-Tag"] = "noindex, nofollow"
                response.headers.append(
                    "Content-Security-Policy",
                    "connect-src 'self'; script-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; frame-src 'self'",
                )
                return response

            yield app
        finally:
            if sessions is not None:
                sessions.db.close()
            if local_engine is not None:
                local_engine.dispose()
            engine.dispose()
            get_settings.cache_clear()


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example-dir", type=Path, default=EXAMPLE_DIR)
    parser.add_argument("--google-client-file", type=Path)
    arguments = parser.parse_args()
    provider = local_google(arguments.google_client_file) if arguments.google_client_file else None
    with preview_app(arguments.example_dir, google=provider) as application:
        uvicorn.run(application, host="127.0.0.1", port=8766 if provider else 8765,
                    proxy_headers=False, access_log=False)

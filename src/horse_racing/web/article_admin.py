"""Operator-only article editing, rendering and publishing."""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import date
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from horse_racing.article_publishing import (
    MAX_ARTICLE_BYTES,
    RACE_TYPES,
    publish_articles,
    validate_article_json,
)
from horse_racing.config import get_settings
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import RaceArticle
from horse_racing.web.article_admin_auth import (
    ADMIN_ARTICLES,
    CALLBACK,
    ArticleAdminAuth,
    csrf_token,
    valid_csrf,
)
from horse_racing.web.race_articles import (
    is_article_slug,
    load_article,
    load_article_editor_race_card,
    load_article_runner_details,
    load_article_summaries,
)

_MAX_FORM_BYTES = 3 * MAX_ARTICLE_BYTES + 4096
_LOG = logging.getLogger(__name__)


async def read_form(request: Request) -> dict[str, str]:
    if request.headers.get("content-type", "").split(";", 1)[0] != (
        "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415, "운영자 화면에서 요청해 주세요.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _MAX_FORM_BYTES:
            raise HTTPException(413, "원고 크기는 256 KiB 이하여야 합니다.")
        data.extend(chunk)
    try:
        fields = parse_qs(data.decode("ascii"), max_num_fields=4, errors="strict")
    except ValueError:
        raise HTTPException(400, "입력 내용을 읽을 수 없습니다.") from None
    if any(len(values) != 1 for values in fields.values()):
        raise HTTPException(400, "입력 양식을 확인해 주세요.")
    return {key: values[0] for key, values in fields.items()}


def article_revision(article: dict) -> str:
    payload = json.dumps(article, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def save_article(writer: sessionmaker[Session], article: dict, slug: str, revision: str) -> None:
    with writer.begin() as session:
        connection = session.connection()
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
            connection.exec_driver_sql("SET LOCAL lock_timeout = '3s'")
        elif slug:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        if slug:
            current = session.scalar(
                select(RaceArticle.content).where(RaceArticle.slug == slug).with_for_update()
            )
            if current is None or (
                current != article and article_revision(current) != revision
            ):
                raise ValueError(
                    "다른 곳에서 이 글이 변경되었습니다. 현재 글을 다시 열어 확인해 주세요."
                )
        publish_articles(session, {article["slug"]: article}, replace=bool(slug))


def create_article_admin_router(
    templates: Jinja2Templates, reader: Callable[[], Session],
) -> APIRouter:
    settings = get_settings()
    try:
        auth = ArticleAdminAuth.from_settings(settings)
    except ValueError:
        _LOG.warning("Article admin login is disabled because its configuration is invalid")
        auth = None
    writer_url = settings.article_writer_database_url
    writer = None
    if auth and writer_url and writer_url.get_secret_value():
        try:
            writer = sessionmaker(bind=create_engine_for_url(writer_url.get_secret_value()))
        except (SQLAlchemyError, ValueError):
            _LOG.warning("Article publishing is disabled because its DB configuration is invalid")
    router = APIRouter(prefix="/admin", include_in_schema=False)

    def auth_config() -> ArticleAdminAuth:
        if not auth:
            raise HTTPException(503, "운영자 로그인이 설정되지 않았습니다.")
        return auth

    def render(request: Request, page: str, status: int = 200, **context) -> Response:
        return templates.TemplateResponse(
            request=request, name=f"article_admin/{page}.html", context=context,
            status_code=status,
        )

    @router.get("/login")
    def login(request: Request) -> Response:
        messages = {
            "retry": "로그인을 완료하지 못했습니다. 다시 시도해 주세요.",
            "denied": "이 구글 계정에 분석글 운영 권한이 없습니다.",
        }
        return render(request, "login", 200 if auth else 503, enabled=bool(auth),
                      message=messages.get(request.query_params.get("status")))

    @router.post("/auth/google")
    def start(request: Request) -> Response:
        return auth_config().start(request)

    @router.get(CALLBACK.removeprefix("/admin"))
    def callback(request: Request) -> Response:
        return auth_config().callback(request)

    @router.post("/logout")
    async def logout(request: Request) -> Response:
        config = auth_config()
        config.check_origin(request)
        token = await run_in_threadpool(config.require_operator, request)
        form = await read_form(request)
        if not valid_csrf(token, form.get("csrf", "")):
            raise HTTPException(403, "운영자 화면에서 다시 시도해 주세요.")
        return await run_in_threadpool(config.logout, token)

    @router.get("/articles")
    def index(request: Request) -> Response:
        token = auth_config().require_operator(request)
        with reader() as session:
            articles = load_article_summaries(session)
        saved = request.query_params.get("saved")
        return render(request, "index", articles=articles, csrf=csrf_token(token),
                      saved=saved if saved and is_article_slug(saved) else None)

    def render_editor(
        request: Request, token: str, slug: str, draft: dict, revision: str, *,
        article: dict | None = None, error: str = "", status: int = 200,
    ) -> Response:
        return render(
            request, "edit", status, csrf=csrf_token(token), slug=slug, draft=draft,
            revision=revision, article=article, error=error, can_publish=writer is not None,
            max_article_bytes=MAX_ARTICLE_BYTES, race_types=RACE_TYPES,
            editor_path=f"{ADMIN_ARTICLES}/{slug}/edit" if slug else ADMIN_ARTICLES + "/new",
        )

    def preview_article(article: dict) -> dict:
        try:
            with reader() as session:
                return {**article, "runner_details": load_article_runner_details(session, article)}
        except SQLAlchemyError:
            _LOG.warning("Current runner details are unavailable for article preview")
            return article

    @router.get("/articles/race-card")
    def race_card(request: Request, race_date: date, race: str = Query(max_length=30)) -> Response:
        auth_config().require_operator(request)
        with reader() as session:
            return JSONResponse(load_article_editor_race_card(session, race_date, race))

    @router.get("/articles/new")
    @router.get("/articles/{slug}/edit")
    def edit(request: Request) -> Response:
        token = auth_config().require_operator(request)
        slug = request.path_params.get("slug", "")
        draft = {}
        if slug:
            with reader() as session:
                draft = load_article(session, slug) if is_article_slug(slug) else None
            if draft is None:
                raise HTTPException(404, "분석글을 찾을 수 없습니다.")
        return render_editor(request, token, slug, draft, article_revision(draft) if slug else "")

    @router.post("/articles/new")
    @router.post("/articles/{slug}/edit")
    async def submit(request: Request) -> Response:
        config = auth_config()
        config.check_origin(request)
        token = await run_in_threadpool(config.require_operator, request)
        slug = request.path_params.get("slug", "")
        form = await read_form(request)
        if not valid_csrf(token, form.get("csrf", "")):
            raise HTTPException(403, "운영자 화면에서 다시 시도해 주세요.")
        action = form.get("action")
        if action not in {"preview", "publish"}:
            raise HTTPException(400, "미리보기 또는 발행을 선택해 주세요.")
        revision = form.get("revision", "")
        if slug and (not is_article_slug(slug) or len(revision) != 64):
            raise HTTPException(400, "편집 화면을 다시 열어 주세요.")
        raw = form.get("document", "").encode()
        try:
            article = validate_article_json(raw)
            if slug and article["slug"] != slug:
                raise ValueError("기존 글의 주소는 변경할 수 없습니다.")
        except ValueError as error:
            try:
                draft = json.loads(raw) if len(raw) <= MAX_ARTICLE_BYTES else {}
                json.dumps(draft, ensure_ascii=False).encode()
            except (ValueError, UnicodeError, RecursionError):
                draft = {}
            return render_editor(
                request, token, slug, draft if isinstance(draft, dict) else {}, revision,
                error=str(error), status=422,
            )
        if action == "preview":
            preview = await run_in_threadpool(preview_article, article)
            return render_editor(request, token, slug, article, revision, article=preview)
        if writer is None:
            return render_editor(request, token, slug, article, revision, status=503,
                                 error="발행용 DB가 설정되지 않았습니다.")
        try:
            await run_in_threadpool(save_article, writer, article, slug, revision)
        except ValueError as error:
            message = str(error) if slug else "같은 주소의 글이 이미 있습니다."
            return render_editor(request, token, slug, article, revision, error=message, status=409)
        except SQLAlchemyError:
            return render_editor(request, token, slug, article, revision, status=503,
                                 error="발행에 실패했습니다. 잠시 후 다시 시도해 주세요.")
        return RedirectResponse(f"{ADMIN_ARTICLES}?saved={article['slug']}", 303)

    return router

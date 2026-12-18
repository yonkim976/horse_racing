"""Request-time checks and private responses for member analysis."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest, digest
from secrets import token_bytes
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from horse_racing.web.member_edition import PublicEdition

MEMBER_ANCHOR = "member-analysis"
MEMBER_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "same-origin",
}
MEMBER_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class MemberSession:
    entitlements: frozenset[str]


class MemberSessions(Protocol):
    def get(self, session_hash: str) -> MemberSession | None: ...

    def logout(self, session_hash: str) -> bool: ...

    def withdraw(self, session_hash: str) -> bool: ...


def session_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


async def member_form(request: Request, *, origin: str, max_num_fields: int = 4) -> dict[str, str]:
    if request.headers.getlist("origin") != [origin]:
        raise HTTPException(403, "마필로그 화면에서 다시 시도해 주세요.", headers=MEMBER_HEADERS)
    content_type = request.headers.get("content-type", "").split(";", 1)[0]
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "마필로그 화면에서 다시 시도해 주세요.", headers=MEMBER_HEADERS)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 2048:
            raise HTTPException(413, "입력 내용이 너무 깁니다.", headers=MEMBER_HEADERS)
        data.extend(chunk)
    try:
        pairs = parse_qsl(data.decode("ascii"), keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=max_num_fields)
    except ValueError:
        raise HTTPException(400, "입력 내용을 읽을 수 없습니다.", headers=MEMBER_HEADERS) from None
    result = dict(pairs)
    if len(result) != len(pairs):
        raise HTTPException(400, "입력 양식을 확인해 주세요.", headers=MEMBER_HEADERS)
    return result


class MemberAccess:
    def __init__(
        self,
        *,
        articles: list[dict],
        is_ready: Callable[[str], bool],
        load_member_article: Callable[[str], dict | None],
        sessions: MemberSessions,
        origin: str,
        session_cookie: str,
        mobile_view: Callable[[Request], bool],
        preview: bool = False,
    ) -> None:
        self.articles = {article["slug"]: article for article in articles}
        self.is_ready = is_ready
        self.load_member_article = load_member_article
        self.sessions = sessions
        self.origin = origin
        self.host = urlsplit(origin).netloc
        self.session_cookie = session_cookie
        self.mobile_view = mobile_view
        self.preview = preview
        self._csrf_secret = token_bytes(32)
        edition = PublicEdition(articles)
        self.public_cards = {card["slug"]: card for card in edition.cards}
        self.next_articles = {
            slug: edition.detail(slug)[1]["next_article"] for slug in self.articles
        }

    def public_articles(self) -> list[dict]:
        return list(self.articles.values())

    def public_url(self, slug: str) -> str:
        if slug not in self.articles:
            return "/articles"
        return f"/articles/{slug}#{MEMBER_ANCHOR}"

    def csrf(self, token: str) -> str:
        return digest(self._csrf_secret, token.encode(), "sha256").hex()

    def verify_csrf(self, token: str, supplied: str) -> bool:
        return bool(token) and compare_digest(self.csrf(token).encode(), supplied.encode())

    def check_host(self, request: Request) -> None:
        if request.headers.getlist("host") != [self.host]:
            raise HTTPException(400, headers=MEMBER_HEADERS)

    def can_withdraw(self, token: str) -> bool:
        return True

    def consume_signup(self, token: str) -> bool:
        return False

    def _session_token(self, request: Request, value: str) -> str:
        return value if MEMBER_TOKEN.fullmatch(value) else ""

    def active_session(self, request: Request) -> tuple[str, MemberSession | None]:
        token = self._session_token(request, request.cookies.get(self.session_cookie, ""))
        if not token:
            return "", None
        return token, self.sessions.get(session_hash(token))

    def page_context(self, request: Request, slug: str, token: str) -> dict:
        public_url = self.public_url(slug)
        card = self.public_cards.get(slug, {})
        query = urlencode({"slug": slug})
        return {
            "slug": slug,
            "member_race": card.get("race", ""),
            "member_question": card.get("title", ""),
            "csrf": self.csrf(token) if token else "",
            "public_url": public_url,
            "return_url": public_url,
            "login_url": f"/member/login?{query}",
            "account_url": f"/member/account?{query}",
            "logout_url": "/member/logout",
            "withdraw_url": "/member/withdraw",
            "mobile_view": self.mobile_view(request),
            "active_nav": "articles",
            "privacy_noindex": True,
            "member_preview": self.preview,
        }

    def account_context(self, request: Request, slug: str, token: str) -> dict:
        context = self.page_context(request, slug, token)
        return {
            **context,
            "can_withdraw": self.can_withdraw(token),
            "reauth_url": context["login_url"] + "&reauth=yes",
        }

    def install(self, app: FastAPI, templates: Jinja2Templates) -> None:
        router = APIRouter(
            prefix="/member", include_in_schema=False, dependencies=[Depends(self.check_host)],
        )

        @router.get("/articles/{slug}")
        def analysis(request: Request, slug: str) -> Response:
            public = self.articles.get(slug)
            if public is None:
                raise HTTPException(404, "분석글을 찾을 수 없습니다.", headers=MEMBER_HEADERS)
            token, session = self.active_session(request)
            member = None
            status = 200
            if not self.is_ready(slug):
                state = "pending"
            elif session is None:
                state, status = "guest", 401
            elif "free_member" not in session.entitlements:
                state, status = "unavailable", 403
            else:
                member = self.load_member_article(slug)
                state = "member" if member else "pending"
            recommendations = public["recommendations"]
            context = self.page_context(request, slug, token if session else "")
            if member and self.consume_signup(token):
                context["member_signed_up"] = True
            return templates.TemplateResponse(
                request=request, name="member/_analysis.html", status_code=status,
                context={
                    **context,
                    "member_state": state,
                    "member": member,
                    "next_article": self.next_articles.get(slug),
                    "member_teaser": public.get("member_teaser") if state == "guest" else None,
                    "public_recommendations": recommendations,
                    "runner_names": {item["number"]: item["name"] for item in recommendations},
                },
                headers=MEMBER_HEADERS,
            )

        @router.get("/account")
        def account(request: Request, slug: str = "") -> Response:
            token, session = self.active_session(request)
            slug = slug if slug in self.articles else ""
            if session is None:
                context = self.page_context(request, slug, "")
                return RedirectResponse(context["login_url"], 303, headers=MEMBER_HEADERS)
            return templates.TemplateResponse(
                request=request, name="member/account.html",
                context=self.account_context(request, slug, token),
                headers=MEMBER_HEADERS,
            )

        async def end_session(request: Request, *, withdraw: bool) -> Response:
            form = await member_form(request, origin=self.origin)
            slug = form.get("slug", "")
            if slug not in self.articles:
                slug = ""

            def stale_form(message: str) -> Response:
                # A previously opened tab may outlive its login. Never re-submit
                # an old form or put a fresh session credential in this response.
                return templates.TemplateResponse(
                    request=request, name="member/session_error.html", status_code=403,
                    context={**self.page_context(request, slug, ""), "error": message},
                    headers=MEMBER_HEADERS,
                )

            token, session = await run_in_threadpool(self.active_session, request)
            if session is None:
                return stale_form("로그인 시간이 지났거나 다른 화면에서 로그아웃했습니다.")
            if not self.verify_csrf(token, form.get("csrf", "")):
                return stale_form("열어 둔 화면의 로그인 정보를 확인할 수 없습니다.")
            if withdraw and form.get("confirm") != "yes":
                context = await run_in_threadpool(self.account_context, request, slug, token)
                return templates.TemplateResponse(
                    request=request, name="member/account.html", status_code=400,
                    context={**context, "error": "탈퇴 내용을 확인해 주세요."},
                    headers=MEMBER_HEADERS,
                )
            if withdraw and not await run_in_threadpool(self.can_withdraw, token):
                context = self.page_context(request, slug, token)
                return RedirectResponse(context["login_url"] + "&reauth=yes", 303,
                                        headers=MEMBER_HEADERS)
            action = self.sessions.withdraw if withdraw else self.sessions.logout
            if not await run_in_threadpool(action, session_hash(token)):
                return stale_form("로그인이 만료되어 요청을 처리하지 못했습니다.")
            response = RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)
            response.delete_cookie(
                self.session_cookie, path="/", secure=self.origin.startswith("https://"),
                httponly=True, samesite="lax",
            )
            return response

        @router.post("/logout")
        async def logout(request: Request) -> Response:
            return await end_session(request, withdraw=False)

        @router.post("/withdraw")
        async def withdraw(request: Request) -> Response:
            return await end_session(request, withdraw=True)

        app.include_router(router)

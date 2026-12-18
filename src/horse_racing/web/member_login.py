"""First-party member sessions backed by Google OpenID Connect."""

from base64 import urlsafe_b64encode
from collections.abc import Callable
from hmac import compare_digest, digest
from secrets import token_urlsafe
from typing import Protocol
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from horse_racing.web import member_policy
from horse_racing.web.member_access import (
    MEMBER_HEADERS,
    MEMBER_TOKEN,
    MemberAccess,
    MemberSessions,
    member_form,
    session_hash,
)
from horse_racing.web.member_google import GoogleAuthError, GoogleOIDC

LOGIN_PATH = "/member/login"
GOOGLE_PATH = "/member/auth/google"
GOOGLE_LOGIN_PATH = GOOGLE_PATH + "/login"
ACCOUNT_PATH = "/member/account"
_CALLBACK_HEADERS = {**MEMBER_HEADERS, "Referrer-Policy": "no-referrer"}
_LOGIN_LIFETIME = 600
_SESSION_LIFETIME = 7 * 24 * 60 * 60
_LOGIN_MODE = "login"
_EXISTING_MODE = "existing"
_REAUTH_MODE = "reauth"


def _flow_scope(mode: str) -> str:
    """Bind sign-in to the current policies while keeping withdrawal available."""
    return mode if mode == _REAUTH_MODE else f"{mode}.{member_policy.POLICY_VERSION}"


class MemberLoginStore(MemberSessions, Protocol):
    def create_flow(self, *, state_hash: str, browser_hash: str, slug: str) -> None: ...

    def consume_flow(self, *, state_hash: str, browser_hash: str) -> str | None: ...

    def sign_in(self, *, subject_hash: str, session_hash: str, previous_hash: str) -> bool: ...

    def sign_in_existing(
        self, *, subject_hash: str, session_hash: str, previous_hash: str,
    ) -> bool: ...

    def reauthenticate(
        self, *, subject_hash: str, session_hash: str, previous_hash: str,
    ) -> bool: ...

    def can_withdraw(self, session_hash: str) -> bool: ...

    def consume_signup(self, session_hash: str) -> bool: ...


class GoogleMemberAccess(MemberAccess):
    def __init__(
        self,
        *,
        articles: list[dict],
        is_ready: Callable[[str], bool],
        load_member_article: Callable[[str], dict | None],
        sessions: MemberLoginStore,
        origin: str,
        mobile_view: Callable[[Request], bool],
        google: GoogleOIDC,
        secret: bytes,
        subject_secret: bytes | None = None,
        operator_subject: Callable[[Request], str | None] | None = None,
    ) -> None:
        location = urlsplit(origin)
        secure = location.scheme == "https"
        if (
            not location.hostname or location.username is not None
            or origin != f"{location.scheme}://{location.netloc}"
            or not (secure or origin == "http://127.0.0.1:8766")
            or len(secret) < 32
            or (subject_secret is not None and len(subject_secret) < 32)
        ):
            raise ValueError("Invalid member authentication configuration")
        cookie_prefix = "__Host-mapilog-member-" if secure else "mapilog-local-member-"
        self._operator_subject = operator_subject
        if operator_subject is not None:
            if not secure or articles:
                raise ValueError("Private signup tests require HTTPS without articles")
            cookie_prefix += "operator-"
        super().__init__(
            articles=articles, is_ready=is_ready, load_member_article=load_member_article,
            sessions=sessions, origin=origin, session_cookie=cookie_prefix + "session",
            mobile_view=mobile_view,
        )
        self.store = sessions
        self.google = google
        self.secure = secure
        self.flow_cookie = cookie_prefix + "flow"
        self.notice_cookie = cookie_prefix + "notice"
        self._secret = secret
        self._subject_secret = secret if subject_secret is None else subject_secret
        self._csrf_secret = self._mac("csrf", "")

    def _mac(self, purpose: str, value: str) -> bytes:
        return digest(self._secret, f"mapilog-members:{purpose}\0{value}".encode(), "sha256")

    def check_host(self, request: Request) -> None:
        super().check_host(request)
        if self._operator_subject is None:
            return
        # Both member routers depend on this check, including the Google callback.
        subject = self._operator_subject(request)
        if not subject:
            raise HTTPException(404, headers=MEMBER_HEADERS)
        request.state.member_operator = self._mac("operator", subject).hex()

    def _scope(self, request: Request, mode: str) -> str:
        scope = _flow_scope(mode)
        if self._operator_subject is not None:
            return f"operator.{request.state.member_operator}.{scope}"
        return scope

    def _form_key(
        self, request: Request, mode: str, browser: str, previous: str, slug: str,
    ) -> str:
        return f"{self._scope(request, mode)}.{browser}.{previous}.{slug}"

    def _session_token(self, request: Request, value: str) -> str:
        token = super()._session_token(request, value)
        if self._operator_subject is not None and token:
            return self._oidc_value("operator-session", token, request.state.member_operator)
        return token

    def public_url(self, slug: str) -> str:
        if self._operator_subject is not None:
            return "/admin/articles"
        return super().public_url(slug)

    def can_withdraw(self, token: str) -> bool:
        return self.store.can_withdraw(session_hash(token))

    def consume_signup(self, token: str) -> bool:
        try:
            return self.store.consume_signup(session_hash(token))
        except SQLAlchemyError:
            return False

    def page_context(self, request: Request, slug: str, token: str) -> dict:
        context = super().page_context(request, slug, token)
        notice = request.cookies.get(self.notice_cookie, "")
        page = request.url.path
        if page == ACCOUNT_PATH and notice == f"account.{slug}":
            context["member_notice"] = (
                "Google 계정을 확인하지 못했습니다. 로그인에 사용한 계정으로 다시 시도해 주세요."
            )
        elif (
            page == f"/member/articles/{slug}" and notice == f"article.{slug}"
            or page == LOGIN_PATH and notice == "login."
        ):
            context["member_notice"] = "Google 로그인을 완료하지 못했습니다. 다시 시도해 주세요."
        elif page == LOGIN_PATH and notice == f"signup.{slug}":
            context["member_notice"] = (
                "선택한 Google 계정으로 로그인하려면 회원 가입 또는 최신 동의가 필요합니다. "
                "아래 필수 항목을 확인하거나 기존 회원 계정으로 다시 로그인해 주세요."
            )
            context["show_signup"] = True
        return context

    def _set_cookie(self, response: Response, name: str, value: str, max_age: int) -> None:
        response.set_cookie(
            name, value, max_age=max_age, path="/", secure=self.secure,
            httponly=True, samesite="lax",
        )

    def _clear_cookie(self, response: Response, name: str) -> None:
        response.delete_cookie(name, path="/", secure=self.secure, httponly=True, samesite="lax")

    def _account_url(self, slug: str) -> str:
        return f"{ACCOUNT_PATH}?{urlencode({'slug': slug})}" if slug else ACCOUNT_PATH

    def _login_retry(
        self, slug: str, *, reauth: bool, headers: dict[str, str], needs_consent: bool = False,
    ) -> Response:
        if reauth:
            target, kind = self._account_url(slug), "account"
        elif needs_consent:
            target = f"{LOGIN_PATH}?{urlencode({'slug': slug})}" if slug else LOGIN_PATH
            kind = "signup"
        elif slug:
            target, kind = self.public_url(slug), "article"
        else:
            target, kind = LOGIN_PATH, "login"
        response = RedirectResponse(target, 303, headers=headers)
        self._set_cookie(response, self.notice_cookie, f"{kind}.{slug}", 60)
        self._clear_cookie(response, self.flow_cookie)
        return response

    def _oidc_value(self, purpose: str, state: str, binding: str) -> str:
        """Derive per-flow credentials without persisting the verifier or nonce."""
        return urlsafe_b64encode(self._mac(purpose, f"{state}.{binding}")).decode().rstrip("=")

    def install(self, app: FastAPI, templates: Jinja2Templates) -> None:
        super().install(app, templates)
        router = APIRouter(
            prefix="/member", include_in_schema=False, dependencies=[Depends(self.check_host)],
        )

        @router.get("/login")
        def login(request: Request, slug: str = "", reauth: str = "") -> Response:
            if slug and slug not in self.articles:
                return RedirectResponse("/articles", 303, headers=MEMBER_HEADERS)
            token, current = self.active_session(request)
            renewing = reauth == "yes" and current is not None
            if not renewing:
                if current and not slug:
                    return RedirectResponse(ACCOUNT_PATH, 303, headers=MEMBER_HEADERS)
                if slug and (current or not self.is_ready(slug)):
                    return RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)

            mode = _REAUTH_MODE if renewing else _LOGIN_MODE
            browser = token_urlsafe(32)
            previous = session_hash(token) if token else ""
            response = templates.TemplateResponse(
                request=request, name="member/login.html", headers=MEMBER_HEADERS,
                context={
                    **self.page_context(
                        request, slug, self._form_key(request, mode, browser, previous, slug),
                    ),
                    "action_url": GOOGLE_PATH,
                    "existing_action_url": GOOGLE_LOGIN_PATH,
                    "existing_csrf": "" if renewing else self.csrf(
                        self._form_key(request, _EXISTING_MODE, browser, previous, slug),
                    ),
                    "reauth": renewing,
                },
            )
            self._set_cookie(response, self.flow_cookie, "form." + browser, _LOGIN_LIFETIME)
            return response

        async def start(request: Request, mode: str) -> Response:
            form = await member_form(
                request, origin=self.origin, max_num_fields=2 if mode == _EXISTING_MODE else 5,
            )
            slug = form.get("slug", "")
            if slug and slug not in self.articles:
                return RedirectResponse("/articles", 303, headers=MEMBER_HEADERS)

            if mode == _LOGIN_MODE and form.get("reauth") == "yes":
                mode = _REAUTH_MODE
            token, current = await run_in_threadpool(self.active_session, request)
            renewing = mode == _REAUTH_MODE
            if renewing and current is None:
                return self._login_retry(slug, reauth=False, headers=MEMBER_HEADERS)
            if not renewing and current is not None:
                target = self.public_url(slug) if slug else ACCOUNT_PATH
                return RedirectResponse(target, 303, headers=MEMBER_HEADERS)
            if not renewing and slug and not await run_in_threadpool(self.is_ready, slug):
                return RedirectResponse(self.public_url(slug), 303, headers=MEMBER_HEADERS)

            cookie_kind, _, browser = request.cookies.get(self.flow_cookie, "").partition(".")
            previous = session_hash(token) if token else ""
            scope = self._scope(request, mode)
            csrf_key = self._form_key(request, mode, browser, previous, slug)
            if (
                cookie_kind != "form" or not MEMBER_TOKEN.fullmatch(browser)
                or (mode == _LOGIN_MODE and not all(
                    form.get(name) == "yes" for name in ("age_confirmed", "terms", "accept")
                ))
                or not self.verify_csrf(csrf_key, form.get("csrf", ""))
            ):
                return self._login_retry(slug, reauth=renewing, headers=MEMBER_HEADERS)

            state = token_urlsafe(32)
            browser = token_urlsafe(32)
            binding = self._mac("flow", f"{scope}.{browser}.{previous}").hex()
            try:
                target = self.google.authorization_url(
                    state=state, nonce=self._oidc_value("nonce", state, binding),
                    verifier=self._oidc_value("verifier", state, binding),
                )
                await run_in_threadpool(
                    self.store.create_flow, state_hash=session_hash(state),
                    browser_hash=binding, slug=slug,
                )
            except (GoogleAuthError, SQLAlchemyError):
                return self._login_retry(slug, reauth=renewing, headers=MEMBER_HEADERS)
            response = RedirectResponse(target, 303, headers=MEMBER_HEADERS)
            self._set_cookie(response, self.flow_cookie, f"{mode}.{browser}", _LOGIN_LIFETIME)
            self._clear_cookie(response, self.notice_cookie)
            return response

        @router.post("/auth/google")
        async def start_signup_or_reauth(request: Request) -> Response:
            return await start(request, _LOGIN_MODE)

        @router.post("/auth/google/login")
        async def start_existing(request: Request) -> Response:
            return await start(request, _EXISTING_MODE)

        @router.get("/auth/callback")
        def callback(request: Request) -> Response:
            states = request.query_params.getlist("state")
            mode, _, browser = request.cookies.get(self.flow_cookie, "").partition(".")
            if (
                len(states) != 1 or not MEMBER_TOKEN.fullmatch(states[0])
                or mode not in {_LOGIN_MODE, _EXISTING_MODE, _REAUTH_MODE}
                or not MEMBER_TOKEN.fullmatch(browser)
            ):
                return RedirectResponse("/articles", 303, headers=_CALLBACK_HEADERS)

            state = states[0]
            token = self._session_token(request, request.cookies.get(self.session_cookie, ""))
            previous = session_hash(token) if token else ""
            scope = self._scope(request, mode)
            binding = self._mac("flow", f"{scope}.{browser}.{previous}").hex()
            renewing = mode == _REAUTH_MODE
            try:
                slug = self.store.consume_flow(state_hash=session_hash(state), browser_hash=binding)
            except SQLAlchemyError:
                return self._login_retry("", reauth=renewing, headers=_CALLBACK_HEADERS)
            if slug is None:
                return RedirectResponse("/articles", 303, headers=_CALLBACK_HEADERS)
            if slug and slug not in self.articles:
                slug = ""

            codes = request.query_params.getlist("code")
            if len(codes) != 1 or not codes[0] or "error" in request.query_params:
                return self._login_retry(slug, reauth=renewing, headers=_CALLBACK_HEADERS)
            new_token = token_urlsafe(32)
            try:
                subject = self.google.exchange(
                    code=codes[0], nonce=self._oidc_value("nonce", state, binding),
                    verifier=self._oidc_value("verifier", state, binding),
                )
                namespace = b"mapilog-members:google-subject\0"
                if self._operator_subject is not None:
                    if not compare_digest(
                        self._mac("operator", subject).hex(), request.state.member_operator,
                    ):
                        raise GoogleAuthError()
                    # Withdrawal in a rehearsal must never remove a public member account.
                    namespace = b"mapilog-members:operator-test\0"
                if renewing:
                    sign_in = self.store.reauthenticate
                elif mode == _EXISTING_MODE:
                    sign_in = self.store.sign_in_existing
                else:
                    sign_in = self.store.sign_in
                signed_in = sign_in(
                    subject_hash=digest(
                        self._subject_secret,
                        namespace + subject.encode(),
                        "sha256",
                    ).hex(),
                    session_hash=session_hash(self._session_token(request, new_token)),
                    previous_hash=previous,
                )
            except (GoogleAuthError, SQLAlchemyError):
                return self._login_retry(slug, reauth=renewing, headers=_CALLBACK_HEADERS)
            if not signed_in:
                return self._login_retry(
                    slug, reauth=renewing, headers=_CALLBACK_HEADERS,
                    needs_consent=mode == _EXISTING_MODE,
                )

            target = self._account_url(slug) if renewing or not slug else self.public_url(slug)
            response = RedirectResponse(target, 303, headers=_CALLBACK_HEADERS)
            self._set_cookie(response, self.session_cookie, new_token, _SESSION_LIFETIME)
            self._clear_cookie(response, self.flow_cookie)
            self._clear_cookie(response, self.notice_cookie)
            return response

        app.include_router(router)

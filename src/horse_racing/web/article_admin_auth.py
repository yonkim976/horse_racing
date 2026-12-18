"""Server-side Google sign-in for the article editor via Supabase Auth."""

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from horse_racing.config import Settings

ADMIN_LOGIN = "/admin/login"
ADMIN_ARTICLES = "/admin/articles"
CALLBACK = "/admin/auth/callback"
_PKCE_LIFETIME = 600
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,3600}")
_CODE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_AUTH_UNAVAILABLE = "로그인 상태를 확인할 수 없습니다. 잠시 후 다시 시도해 주세요."


def _valid_origin(value: str) -> bool:
    url = urlsplit(value)
    return (
        bool(url.hostname) and not (url.username or url.password or url.path or url.query
                                    or url.fragment)
        and (url.scheme == "https" or (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        ))
    )


@dataclass(frozen=True)
class ArticleAdminAuth:
    origin: str
    api_url: str
    api_key: str = field(repr=False)
    operator_ids: frozenset[UUID]

    @classmethod
    def from_settings(cls, settings: Settings):
        origin = (settings.article_admin_origin or "").rstrip("/")
        supabase_url = (settings.article_admin_supabase_url or "").rstrip("/")
        key = settings.article_admin_supabase_key
        if not (origin and supabase_url and key and key.get_secret_value()):
            return None
        if not (_valid_origin(origin) and _valid_origin(supabase_url)):
            raise ValueError("Invalid article admin or Supabase origin")
        operator_ids = frozenset(
            UUID(value.strip()) for value in settings.article_admin_user_ids.split(",")
            if value.strip()
        )
        return cls(origin, supabase_url + "/auth/v1", key.get_secret_value(), operator_ids)

    @property
    def secure(self) -> bool:
        return self.origin.startswith("https://")

    def cookie_name(self, kind: str) -> str:
        return f"{'__Host-' if self.secure else ''}mapilog-article-{kind}"

    def set_cookie(self, response: Response, kind: str, value: str, lifetime: int) -> None:
        response.set_cookie(
            self.cookie_name(kind), value, max_age=lifetime, path="/", secure=self.secure,
            httponly=True, samesite="lax",
        )

    def clear_cookie(self, response: Response, kind: str) -> None:
        self.set_cookie(response, kind, "", 0)

    def check_origin(self, request: Request) -> None:
        if request.headers.getlist("origin") != [self.origin]:
            raise HTTPException(403, "운영자 화면에서 요청해 주세요.")

    def start(self, request: Request) -> Response:
        self.check_origin(request)
        verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        query = urlencode({
            "provider": "google",
            "redirect_to": self.origin + CALLBACK,
            "code_challenge": challenge,
            "code_challenge_method": "s256",
            "prompt": "select_account",
        })
        response = RedirectResponse(f"{self.api_url}/authorize?{query}", 303)
        self.set_cookie(response, "pkce", verifier, _PKCE_LIFETIME)
        return response

    def request(self, method: str, path: str, *, token: str = "", **kwargs) -> httpx.Response:
        headers = {"apikey": self.api_key}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with httpx.Client(follow_redirects=False, timeout=5.0) as client:
            return client.request(method, self.api_url + path, headers=headers, **kwargs)

    def _operator_user(self, token: str) -> dict | None:
        try:
            response = self.request("GET", "/user", token=token)
            if response.status_code in {401, 403, 404}:
                return None
            response.raise_for_status()
            user = response.json()
            if (
                isinstance(user, dict)
                and UUID(str(user.get("id"))) in self.operator_ids
                and user.get("is_anonymous") is not True
            ):
                return user
        except (httpx.HTTPError, TypeError, ValueError):
            raise HTTPException(503, _AUTH_UNAVAILABLE) from None
        return None

    def _operator(self, token: str) -> bool:
        user = self._operator_user(token)
        if user is None:
            return False
        try:
            return any(
                isinstance(identity, dict) and identity.get("provider") == "google"
                for identity in user.get("identities") or ()
            )
        except TypeError:
            raise HTTPException(503, _AUTH_UNAVAILABLE) from None

    def operator_google_subject(self, request: Request) -> str | None:
        """Return the linked Google subject of a verified article operator session."""
        token = request.cookies.get(self.cookie_name("session"), "")
        if not _TOKEN.fullmatch(token):
            return None
        try:
            user = self._operator_user(token)
        except RecursionError:
            raise HTTPException(503, _AUTH_UNAVAILABLE) from None
        if user is None or user.get("is_anonymous") is not False:
            return None
        identities = user.get("identities")
        if not isinstance(identities, list) or not all(
            isinstance(identity, dict) for identity in identities
        ):
            return None
        google_identities = [
            identity for identity in identities if identity.get("provider") == "google"
        ]
        if len(google_identities) != 1:
            return None
        identity = google_identities[0]
        identity_data = identity.get("identity_data")
        if not isinstance(identity_data, dict):
            return None
        subject = identity_data.get("sub")
        # Supabase Auth serializes its provider_id as id in the /user response.
        if (
            isinstance(subject, str)
            and 1 <= len(subject) <= 255
            and subject.isascii()
            and subject.isprintable()
            and subject.strip()
            and identity.get("id") == subject
            and identity.get("provider_id", subject) == subject
        ):
            return subject
        return None

    def callback(self, request: Request) -> Response:
        verifier = request.cookies.get(self.cookie_name("pkce"), "")
        codes = request.query_params.getlist("code")
        target = ADMIN_LOGIN + "?status=retry"
        token = ""
        lifetime = 0
        if len(codes) == 1 and _CODE.fullmatch(codes[0]) and _CODE.fullmatch(verifier):
            try:
                exchange = self.request("POST", "/token?grant_type=pkce", json={
                    "auth_code": codes[0], "code_verifier": verifier,
                })
                exchange.raise_for_status()
                result = exchange.json()
                token = result["access_token"]
                lifetime = min(int(result["expires_in"]), 3600)
                if not (lifetime > 0 and isinstance(token, str) and _TOKEN.fullmatch(token)):
                    raise ValueError("Invalid Auth response")
                target = ADMIN_ARTICLES if self._operator(token) else ADMIN_LOGIN + "?status=denied"
            except (httpx.HTTPError, ValueError, KeyError, TypeError, HTTPException):
                pass
        response = RedirectResponse(target, 303)
        self.clear_cookie(response, "pkce")
        if target == ADMIN_ARTICLES:
            self.set_cookie(response, "session", token, lifetime)
        else:
            self.clear_cookie(response, "session")
        return response

    def require_operator(self, request: Request) -> str:
        token = request.cookies.get(self.cookie_name("session"), "")
        if not (_TOKEN.fullmatch(token) and self._operator(token)):
            raise HTTPException(303, headers={"Location": ADMIN_LOGIN})
        return token

    def logout(self, token: str) -> Response:
        try:
            self.request("POST", "/logout?scope=local", token=token)
        except httpx.HTTPError:
            pass
        response = RedirectResponse(ADMIN_LOGIN, 303)
        self.clear_cookie(response, "session")
        return response


def csrf_token(session_token: str) -> str:
    return hmac.new(session_token.encode(), b"mapilog-article-editor", "sha256").hexdigest()


def valid_csrf(session_token: str, provided: str) -> bool:
    return hmac.compare_digest(csrf_token(session_token).encode(), provided.encode())

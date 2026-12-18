from copy import deepcopy
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException, Request

from horse_racing.web.article_admin_auth import ArticleAdminAuth

OPERATOR = UUID("9512591c-6843-46fb-84ea-19b916444e61")
SUBJECT = "104080309103000000000"
GOOGLE_IDENTITY = {
    "provider": "google",
    "id": SUBJECT,
    "identity_id": "1633d742-3016-44a9-a469-a6460eda6714",
    "identity_data": {"sub": SUBJECT},
}
OPERATOR_USER = {
    "id": str(OPERATOR),
    "is_anonymous": False,
    "identities": [GOOGLE_IDENTITY],
    "user_metadata": {"sub": "self-reported"},
    "email": "operator@example.test",
}


@pytest.fixture
def admin_auth():
    return ArticleAdminAuth(
        "https://mapilog.example.test", "https://auth.example.test/auth/v1",
        "sb_publishable_test", frozenset({OPERATOR}),
    )


def browser_request(admin_auth, token="operator.access.token", cookie_kind="session"):
    headers = [(b"authorization", b"Bearer unused-browser-authorization")]
    if token is not None:
        cookie = f"{admin_auth.cookie_name(cookie_kind)}={token}"
        headers.append((b"cookie", cookie.encode()))
    return Request({"type": "http", "headers": headers})


@pytest.fixture
def upstream(monkeypatch, admin_auth):
    def configure(status=200, *, user=OPERATOR_USER, content=None, timeout=False):
        def auth_request(self, method, path, *, token=""):
            assert self is admin_auth
            assert (method, path, token) == ("GET", "/user", "operator.access.token")
            request = httpx.Request(method, self.api_url + path)
            if timeout:
                raise httpx.ReadTimeout("upstream timeout", request=request)
            if content is not None:
                return httpx.Response(status, request=request, content=content)
            return httpx.Response(status, request=request, json=user)

        monkeypatch.setattr(ArticleAdminAuth, "request", auth_request)

    return configure


def test_only_the_provider_subject_from_the_verified_operator_session_is_returned(
    admin_auth, upstream,
):
    user = deepcopy(OPERATOR_USER)
    user["identities"].insert(0, {"provider": "email", "identity_data": {"sub": "email-id"}})
    user["identities"][1]["provider_id"] = SUBJECT
    upstream(user=user)

    assert admin_auth.operator_google_subject(browser_request(admin_auth)) == SUBJECT


def test_supabase_rest_identity_id_is_the_provider_id(admin_auth, upstream):
    upstream()

    assert admin_auth.operator_google_subject(browser_request(admin_auth)) == SUBJECT


@pytest.mark.parametrize(("token", "cookie_kind"), [
    (None, "session"), ("invalid token", "session"), ("operator.access.token", "pkce"),
])
def test_missing_or_invalid_cookie_skips_upstream(admin_auth, monkeypatch, token, cookie_kind):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Supabase was called without a valid operator session cookie")

    monkeypatch.setattr(ArticleAdminAuth, "request", unexpected_request)

    request = browser_request(admin_auth, token, cookie_kind)
    assert admin_auth.operator_google_subject(request) is None


@pytest.mark.parametrize("status", [401, 403, 404])
def test_rejected_sessions_do_not_return_a_subject(admin_auth, upstream, status):
    upstream(status)

    assert admin_auth.operator_google_subject(browser_request(admin_auth)) is None


@pytest.mark.parametrize("fields", [
    {"id": "afba0471-21a4-48b2-80a9-283c62b269c5"},
    {"is_anonymous": True},
    {"is_anonymous": None},
    {"is_anonymous": "false"},
    {"identities": []},
    {"identities": {"google": GOOGLE_IDENTITY}},
    {"identities": ["google", GOOGLE_IDENTITY]},
    {"identities": [GOOGLE_IDENTITY, GOOGLE_IDENTITY]},
    {"identities": [{"provider": "email", "identity_data": {"sub": SUBJECT}}]},
])
def test_operator_and_unambiguous_google_identity_are_required(admin_auth, upstream, fields):
    upstream(user={**OPERATOR_USER, **fields})

    assert admin_auth.operator_google_subject(browser_request(admin_auth)) is None


@pytest.mark.parametrize("identity", [
    {"provider": "google", "id": SUBJECT},
    {"provider": "google", "identity_data": {"sub": SUBJECT}},
    {**GOOGLE_IDENTITY, "identity_data": {"sub": 123}},
    {**GOOGLE_IDENTITY, "identity_data": {"sub": "wrong-account"}},
    {**GOOGLE_IDENTITY, "provider_id": "wrong-account"},
    *[
        {"provider": "google", "id": invalid, "identity_data": {"sub": invalid}}
        for invalid in ("", " ", "가", "sample\nsubject", "a" * 256)
    ],
])
def test_google_subject_must_be_well_formed_and_match_provider_id(admin_auth, upstream, identity):
    upstream(user={**OPERATOR_USER, "identities": [identity]})

    assert admin_auth.operator_google_subject(browser_request(admin_auth)) is None


@pytest.mark.parametrize("response_options", [
    {"status": 500}, {"status": 429}, {"timeout": True},
    {"content": b"invalid JSON"}, {"content": b"[" * 10_000 + b"]" * 10_000},
    {"user": {"id": "bad-uuid"}},
])
def test_upstream_failures_close_operator_verification(admin_auth, upstream, response_options):
    upstream(**response_options)

    with pytest.raises(HTTPException) as error:
        admin_auth.operator_google_subject(browser_request(admin_auth))

    assert error.value.status_code == 503

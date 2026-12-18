"""Full app boundaries. No external requests, Google credentials or real accounts."""

import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from bs4 import BeautifulSoup
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from test_member_google import (
    CLIENT_ID,
    CLIENT_SECRET,
    JWKS_ENDPOINT,
    TOKEN_ENDPOINT,
    public_jwk,
    signed_token,
)

from horse_racing.web import member_runtime as runtime
from horse_racing.web.app import create_app
from horse_racing.web.database import create_web_session_factory
from horse_racing.web.member_google import GoogleOIDC
from horse_racing.web.member_store import create_test_schema
from scripts.member_beta_preview import EXAMPLE_DIR, local_google, preview_app

SLUG = "2026-12-18-busan-8r"
CALLBACK = "/member/auth/callback"
URL = runtime.LOCAL_SITE + CALLBACK


def test_real_router_provider_and_storage_work_together():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    params = {}

    def handle(request):
        if str(request.url) == JWKS_ENDPOINT:
            return httpx.Response(200, json={"keys": [public_jwk(key)]})
        assert str(request.url) == TOKEN_ENDPOINT
        data = parse_qs(request.content.decode())
        verifier = data["code_verifier"][0].encode()
        digest = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).decode().rstrip("=")
        assert digest == params["code_challenge"][0]
        assert data["redirect_uri"] == [URL]
        return httpx.Response(200, json={
            "id_token": signed_token(key, nonce=params["nonce"][0]),
            "access_token": "test-only-access",
        })

    google = GoogleOIDC(CLIENT_ID, CLIENT_SECRET, URL, transport=httpx.MockTransport(handle))
    with preview_app(google=google) as app, TestClient(
        app, base_url=runtime.LOCAL_SITE, follow_redirects=False,
    ) as client:
        deep = f"/member/articles/{SLUG}"
        login = f"/member/login?slug={SLUG}"
        assert client.get(deep).status_code == 401
        for agent in ("Mozilla/5.0 iPhone", "Mozilla/5.0"):
            page = client.get(login, headers={"User-Agent": agent})
            assert page.status_code == 200
            dom = BeautifulSoup(page.content, "html.parser")
            form = dom.select_one('form[action="/member/auth/google"]')
            assert form.select_one('input[name="age_confirmed"][required]:not([checked])')
            assert form.select_one('input[name="terms"][required]:not([checked])')
            assert form.select_one('input[name="accept"][required]:not([checked])')
            assert not form.select('input:not([type="hidden"]):not([type="checkbox"])')
            assert "preview-reader" not in page.text
        result = client.post("/member/auth/google", headers={"Origin": runtime.LOCAL_SITE}, data={
            "slug": SLUG, "csrf": form.select_one('[name="csrf"]')["value"],
            "age_confirmed": "yes", "terms": "yes", "accept": "yes",
        })
        assert result.status_code == 303
        location = urlsplit(result.headers["location"])
        assert location.hostname == "accounts.google.com"
        params.update(parse_qs(location.query))
        query = {"state": params["state"][0], "code": "example-code"}
        done = client.get(CALLBACK, params=query)
        assert done.status_code == 303
        assert done.headers["location"] == f"/articles/{SLUG}#member-analysis"
        assert done.headers["referrer-policy"] == "no-referrer"
        assert done.headers["cache-control"] == "private, no-store"
        assert "test-only-access" not in str(done.headers)
        assert client.get("/admin").status_code != 200
        private = client.get(deep)
        assert private.status_code == 200 and 'data-member-state="member"' in private.text
        assert 'data-member-state="member"' not in client.get(f"/articles/{SLUG}").text
        assert "data-member-sign-up" in private.text
        assert "data-member-sign-up" not in client.get(deep).text
        assert client.get(CALLBACK, params=query).headers["location"] == "/articles"
        account = client.get("/member/account")
        assert account.status_code == 200 and "테스트 계정" not in account.text
        dom = BeautifulSoup(account.content, "html.parser")
        form = dom.select_one('form[action="/member/logout"]')
        assert client.post("/member/logout", data={
            "csrf": form.select_one('[name="csrf"]')["value"],
        }, headers={"Origin": runtime.LOCAL_SITE}).status_code == 303
        assert client.get(deep).status_code == 401


def test_unexpected_callback_error_returns_private_response_and_redacted_log(capsys, caplog):
    code = "synthetic-authorization-code"
    detail = "synthetic-private-error-detail"
    exchanged_codes = []

    def handle(request):
        assert str(request.url) == TOKEN_ENDPOINT
        exchanged_codes.extend(parse_qs(request.content.decode())["code"])
        raise RuntimeError(f"{detail}: {code}")

    google = GoogleOIDC(CLIENT_ID, CLIENT_SECRET, URL, transport=httpx.MockTransport(handle))
    with preview_app(google=google) as app, TestClient(
        app, base_url=runtime.LOCAL_SITE, follow_redirects=False,
    ) as client:
        page = client.get(f"/member/login?slug={SLUG}")
        dom = BeautifulSoup(page.content, "html.parser")
        form = dom.select_one('form[action="/member/auth/google"]')
        start = client.post("/member/auth/google", headers={"Origin": runtime.LOCAL_SITE}, data={
            "slug": SLUG, "csrf": form.select_one('[name="csrf"]')["value"],
            "age_confirmed": "yes", "terms": "yes", "accept": "yes",
        })
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        response = client.get(CALLBACK, params={"state": state, "code": code})

    assert exchanged_codes == [code]
    assert response.status_code == 500
    assert response.text == "회원 요청을 처리할 수 없습니다. 잠시 후 다시 시도해 주세요."
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "set-cookie" not in response.headers and "location" not in response.headers
    captured = capsys.readouterr()
    assert '"event":"member_request_failed"' in captured.out
    observed = str(response.headers) + response.text + captured.out + captured.err + caplog.text
    assert all(value not in observed for value in (code, state, detail))


def test_local_client_must_be_separate(tmp_path):
    path = tmp_path / "client.json"

    def write(*urls, project="mapilog-auth-dev-509017", origins=None):
        path.write_text(json.dumps({"web": {
            "project_id": project, "javascript_origins": origins or [],
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "redirect_uris": list(urls),
        }}))

    for project in ("mapilog-509017", "other", None):
        write(URL, project=project)
        with pytest.raises(ValueError):
            local_google(path)
    write(URL, origins=[runtime.SITE])
    with pytest.raises(ValueError):
        local_google(path)
    write(URL, runtime.SITE + CALLBACK)
    with pytest.raises(ValueError):
        local_google(path)
    write(URL)
    assert isinstance(local_google(path), GoogleOIDC)


@pytest.mark.parametrize("url", [
    "sqlite://", "postgresql+psycopg://postgres:p@db/db?sslmode=verify-full",
    "postgresql+psycopg://mapilog_member_app:p@db/db?sslmode=require",
    "postgresql+psycopg://mapilog_member_app:p@db/db?sslmode=verify-full&user=postgres",
])
def test_reject_unsafe_member_database(monkeypatch, url):
    monkeypatch.setenv("MAPILOG_MEMBER_DATABASE_URL", url)
    with pytest.raises(ValueError):
        runtime.member_engine()


def test_production_wiring(monkeypatch, tmp_path):
    web_sessions = create_web_session_factory(f"sqlite:///{tmp_path / 'public.sqlite3'}")
    monkeypatch.setenv("MAPILOG_MEMBER_ENABLED", "0")
    with TestClient(create_app(web_sessions)) as client:
        assert client.get("/member/login").status_code == 404
    monkeypatch.setenv("MAPILOG_MEMBER_ENABLED", "1")
    monkeypatch.delenv("MAPILOG_MEMBER_SECRET_HEX", raising=False)
    with pytest.raises(ValueError):
        create_app(web_sessions)
    monkeypatch.setenv("MAPILOG_MEMBER_GOOGLE_CLIENT_ID", "12-" + CLIENT_ID)
    monkeypatch.setenv("MAPILOG_MEMBER_GOOGLE_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setenv("MAPILOG_MEMBER_SECRET_HEX", secrets.token_hex(32))
    monkeypatch.setenv("MAPILOG_MEMBER_SUBJECT_KEY_HEX", secrets.token_hex(32))
    monkeypatch.setenv("MAPILOG_MEMBER_CONTENT_DIR", str(EXAMPLE_DIR))
    with pytest.raises(ValueError):
        create_app(web_sessions)
    monkeypatch.delenv("MAPILOG_MEMBER_CONTENT_DIR")
    engine = create_engine(f"sqlite:///{tmp_path / 'accounts.db'}")
    create_test_schema(engine)
    monkeypatch.setattr(runtime, "member_engine", lambda: engine)
    with TestClient(
        create_app(web_sessions), base_url=runtime.SITE, follow_redirects=False,
    ) as client:
        assert client.get(CALLBACK, headers={"host": "www.mapilog.xyz"}).status_code == 400
        page = client.get("/member/login")
        assert page.status_code == 200
        assert "data-container=" not in page.text and CLIENT_SECRET not in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert "__Host-mapilog-member-flow" in page.headers["set-cookie"]
        assert "Secure" in page.headers["set-cookie"] and "HttpOnly" in page.headers["set-cookie"]
        assert 'href="/member/account"' in client.get("/guide").text
        policy = client.get("/privacy").text
        for notice in ('id="membership"', "만 19세", "생년월일", "매시 17분", "회원 설정",
                       "Google 계정 인증", "서울", "도쿄", "이메일 확인 여부"):
            assert notice in policy
        assert client.get("/member/articles/" + SLUG).status_code == 404
        response = None
        for i in range(21):
            if i % 2:
                response = client.get(CALLBACK)
            else:
                response = client.post(
                    "/member/auth/google/login", headers={"Origin": runtime.SITE},
                )
            if response.status_code == 429:
                break
        assert response.status_code == 429
        assert response.headers["cache-control"] == "private, no-store"
    engine.dispose()
    web_sessions.kw["bind"].dispose()

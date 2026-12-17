import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from horse_racing.web import member_login, member_store
from horse_racing.web.member_google import GoogleAuthError
from horse_racing.web.seo import search_metadata, structured_data

SLUG = "2026-12-18-busan-8r"
ARTICLE = f"/articles/{SLUG}#member-analysis"
ANALYSIS = f"/member/articles/{SLUG}"
CALLBACK = "/member/auth/callback"
LOGIN = f"/member/login?slug={SLUG}"
ACCOUNT = f"/member/account?slug={SLUG}"
REAUTH = LOGIN + "&reauth=yes"
START = "/member/auth/google"
ORIGIN = "https://mapilog.test"
ORIGIN_HEADER = {"Origin": ORIGIN}
SESSION = "__Host-mapilog-member-session"
FLOW = "__Host-mapilog-member-flow"
PRIVATE_TEXT = "심층 해설 전용 원고"


class FakeGoogle:
    def __init__(self):
        self.authorizations = {}
        self.exchanges = []

    def authorization_url(self, *, state, nonce, verifier):
        assert len(state) == len(nonce) == len(verifier) == 43
        assert len({state, nonce, verifier}) == 3
        self.authorizations[state] = (nonce, verifier)
        return f"https://accounts.google.test/authorize?state={state}"

    def exchange(self, *, code, nonce, verifier):
        assert (nonce, verifier) in self.authorizations.values()
        self.exchanges.append(code)
        if code == "invalid-code":
            raise GoogleAuthError()
        return "another-google-subject" if code == "another-account" else "google-subject"


@pytest.fixture
def member_app(tmp_path, monkeypatch):
    time = [datetime(2026, 12, 17, tzinfo=UTC)]
    monkeypatch.setattr(member_store, "_utcnow", lambda: time[0])
    engine = create_engine(f"sqlite:///{tmp_path / 'members.sqlite3'}")
    member_store.create_test_schema(engine)
    store = member_store.MemberStore(engine)
    google = FakeGoogle()
    reads = []
    ready = {SLUG}
    web = Path(member_login.__file__).parent
    public_path = Path(__file__).resolve().parents[1] / "examples/member_beta_demo/public.json"
    article = json.loads(public_path.read_text())

    def load_member(slug):
        reads.append(slug)
        return {"sections": {"judgment": PRIVATE_TEXT}}

    def application(secret=b"t" * 32):
        access = member_login.GoogleMemberAccess(
            articles=[article], is_ready=ready.__contains__, load_member_article=load_member,
            sessions=store, origin=ORIGIN,
            mobile_view=lambda request: "Mobile" in request.headers.get("user-agent", ""),
            google=google, secret=secret, subject_secret=b"s" * 32,
        )
        app = FastAPI()
        app.mount("/static", StaticFiles(directory=web / "static"), name="static")
        templates = Jinja2Templates(directory=web / "templates")
        templates.env.globals.update(
            search_metadata=search_metadata, structured_data=structured_data,
        )
        access.install(app, templates)
        return app

    try:
        yield application, google, time, reads, ready
    finally:
        engine.dispose()


def form_fields(response, action):
    assert response.status_code == 200
    form = BeautifulSoup(response.content, "html.parser").select_one(f'form[action="{action}"]')
    assert form is not None
    return {field["name"]: field.get("value", "") for field in form.select('input[type="hidden"]')}


def begin(client, login=LOGIN):
    login_page = client.get(login)
    fields = form_fields(login_page, START)
    form = BeautifulSoup(login_page.content, "html.parser").select_one(f'form[action="{START}"]')
    checks = form.select('input[type="checkbox"]')
    if fields.get("reauth") != "yes":
        assert {check["name"] for check in checks} == {"age_confirmed", "accept"}
        assert all(check["value"] == "yes" and check.has_attr("required") for check in checks)
        fields.update({check["name"]: check["value"] for check in checks})
    else:
        assert not checks
    response = client.post(START, data=fields, headers=ORIGIN_HEADER)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.netloc == "accounts.google.test"
    return parse_qs(location.query)["state"][0]


def provider_callback(client, state, **result):
    return client.get(CALLBACK + "?" + urlencode({"state": state, **result}))


def assert_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow"


def test_google_sign_in_is_bound_to_browser_and_shared_across_workers(member_app):
    make_app, google, _, reads, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as starter,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as other,
    ):
        guest = starter.get(ANALYSIS)
        assert guest.status_code == 401
        assert_private(guest)
        assert PRIVATE_TEXT not in guest.text
        assert not reads

        state = begin(starter)
        flow_cookie = starter.cookies[FLOW]
        assert provider_callback(other, state, code="code").headers["location"] == "/articles"
        assert not google.exchanges
        other.cookies.set(FLOW, flow_cookie, domain="mapilog.test", path="/")
        assert other.get(CALLBACK + f"?state={state}&state={state}&code=code").status_code == 303
        assert not google.exchanges

        authenticated = provider_callback(other, state, code="code")
        assert authenticated.headers["location"] == ARTICLE
        assert authenticated.headers["referrer-policy"] == "no-referrer"
        assert_private(authenticated)
        cookie = next(
            h for h in authenticated.headers.get_list("set-cookie") if h.startswith(SESSION)
        )
        assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"))
        assert "Domain=" not in cookie
        assert google.exchanges == ["code"]
        assert provider_callback(starter, state, code="code").headers["location"] == "/articles"
        assert google.exchanges == ["code"]
        assert starter.get(ANALYSIS).status_code == 401

        member = other.get(ANALYSIS)
        assert member.status_code == 200
        assert PRIVATE_TEXT in member.text
        assert "data-member-sign-up" in member.text
        assert "data-member-sign-up" not in other.get(ANALYSIS).text


@pytest.mark.parametrize("result", [{"error": "access_denied"}, {"code": "invalid-code"}])
def test_failed_google_flow_returns_to_public_article_and_cannot_be_replayed(member_app, result):
    make_app, google, _, reads, _ = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        state = begin(client)
        flow_cookie = client.cookies[FLOW]
        failed = provider_callback(client, state, **result)
        assert failed.headers["location"] == ARTICLE
        assert failed.headers["referrer-policy"] == "no-referrer"
        assert_private(failed)
        for value in result.values():
            assert value not in failed.headers["location"]
        assert SESSION not in client.cookies
        assert "다시 시도해 주세요" in client.get(ANALYSIS).text
        assert not reads
        client.cookies.set(FLOW, flow_cookie, domain="mapilog.test", path="/")
        provider_callback(client, state, code="code")
        assert "code" not in google.exchanges
        assert SESSION not in client.cookies


def test_google_start_requires_intent_valid_origin_and_ready_article(member_app):
    make_app, google, time, _, ready = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        fields = form_fields(client.get(LOGIN), START)
        agreed = {**fields, "age_confirmed": "yes", "accept": "yes"}
        bad_slug = {**agreed, "slug": "https://redirect.test"}
        unknown_article = client.post(START, data=bad_slug, headers=ORIGIN_HEADER)
        assert unknown_article.headers["location"] == "/articles"
        assert client.post(START, data=agreed).status_code == 403
        assert client.post(START, data=agreed, headers={
            **ORIGIN_HEADER, "Host": "another.test",
        }).status_code == 400
        assert client.post(START, data={**agreed, "csrf": "bad"}, headers=ORIGIN_HEADER).headers[
            "location"
        ] == ARTICLE
        assert not google.authorizations
        state = begin(client)
        time[0] += timedelta(minutes=10)
        assert provider_callback(client, state, code="code").headers["location"] == "/articles"
        assert not google.exchanges
        ready.clear()
        assert client.get(LOGIN).headers["location"] == ARTICLE
        assert client.get(ANALYSIS).status_code == 200
        assert PRIVATE_TEXT not in client.get(ANALYSIS).text


@pytest.mark.parametrize("user_agent", ["Desktop", "Mobile"])
def test_google_start_requires_age_confirmation_and_privacy_consent_independently(
    member_app, user_agent,
):
    make_app, google, _, _, _ = member_app
    with TestClient(
        make_app(), base_url=ORIGIN, follow_redirects=False, headers={"User-Agent": user_agent},
    ) as client:
        for checks in ({"accept": "yes"}, {"age_confirmed": "yes"}):
            page = client.get(LOGIN)
            fields = form_fields(page, START)
            assert "만 19세 생일부터" in page.text
            assert 'href="/privacy#rights"' in page.text
            rejected = client.post(START, data={**fields, **checks}, headers=ORIGIN_HEADER)
            assert rejected.headers["location"] == ARTICLE
        assert not google.authorizations
        assert not google.exchanges
        assert SESSION not in client.cookies
        begin(client)


def test_pre_age_check_login_form_and_pending_flow_are_rejected(member_app, monkeypatch):
    make_app, google, _, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as form_client,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as callback_client,
    ):
        with monkeypatch.context() as legacy:
            legacy.setattr(member_login, "_LOGIN_MODE", "login")
            old_form = form_fields(form_client.get(LOGIN), START)
            old_state = begin(callback_client)

        rejected = form_client.post(
            START, data={**old_form, "age_confirmed": "yes", "accept": "yes"},
            headers=ORIGIN_HEADER,
        )
        assert rejected.headers["location"] == ARTICLE
        assert list(google.authorizations) == [old_state]
        assert provider_callback(callback_client, old_state, code="code").headers["location"] == (
            "/articles"
        )
        assert not google.exchanges
        assert SESSION not in callback_client.cookies


def test_withdrawal_requires_recent_same_account_and_explicit_confirmation(member_app):
    make_app, _, time, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as other,
    ):
        assert provider_callback(client, begin(client, "/member/login"), code="code").headers[
            "location"
        ] == "/member/account"
        same_user = provider_callback(other, begin(other), code="code")
        assert same_user.headers["location"] == ARTICLE
        token = client.cookies[SESSION]
        stale = form_fields(client.get(ACCOUNT), "/member/withdraw")
        stale["confirm"] = "yes"
        time[0] += timedelta(minutes=10)

        old_withdrawal = client.post("/member/withdraw", data=stale, headers=ORIGIN_HEADER)
        assert old_withdrawal.headers["location"] == REAUTH
        mismatch = provider_callback(client, begin(client, REAUTH), code="another-account")
        assert mismatch.headers["location"] == ACCOUNT
        assert token == client.cookies[SESSION]
        assert "다시 시도해 주세요" in client.get(ACCOUNT).text
        assert other.get(ANALYSIS).status_code == 200

        renewed = provider_callback(client, begin(client, REAUTH), code="code")
        assert renewed.headers["location"] == ACCOUNT
        assert token != client.cookies[SESSION]
        assert client.post("/member/withdraw", data=stale, headers=ORIGIN_HEADER).status_code == 403
        fields = form_fields(client.get(ACCOUNT), "/member/withdraw")
        unconfirmed = client.post("/member/withdraw", data=fields, headers=ORIGIN_HEADER)
        assert unconfirmed.status_code == 400
        result = client.post(
            "/member/withdraw", data={**fields, "confirm": "yes"}, headers=ORIGIN_HEADER,
        )
        assert result.headers["location"] == ARTICLE
        assert SESSION not in client.cookies
        assert other.get(ANALYSIS).status_code == 401


def test_signing_out_revokes_current_session_and_pending_reauth(member_app):
    make_app, google, _, _, _ = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        provider_callback(client, begin(client), code="code")
        token = client.cookies[SESSION]
        fields = form_fields(client.get(ACCOUNT), "/member/logout")
        pending = begin(client, REAUTH)
        result = client.post("/member/logout", data=fields, headers=ORIGIN_HEADER)
        assert result.headers["location"] == ARTICLE
        assert SESSION not in client.cookies
        assert provider_callback(client, pending, code="code").headers["location"] == "/articles"
        assert google.exchanges == ["code"]
        client.cookies.set(SESSION, token, domain="mapilog.test", path="/")
        assert client.get(ANALYSIS).status_code == 401


def test_rotating_flow_secret_preserves_member_identity(member_app):
    make_app, _, _, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as original,
        TestClient(make_app(b"r" * 32), base_url=ORIGIN, follow_redirects=False) as rotated,
    ):
        provider_callback(original, begin(original), code="code")
        assert "data-member-sign-up" in original.get(ANALYSIS).text
        provider_callback(rotated, begin(rotated), code="code")
        article = rotated.get(ANALYSIS)
        assert PRIVATE_TEXT in article.text
        assert "data-member-sign-up" not in article.text

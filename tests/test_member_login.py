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
from sqlalchemy import create_engine, select

from horse_racing.web import member_login, member_policy, member_store
from horse_racing.web.member_google import GoogleAuthError
from horse_racing.web.seo import search_metadata, structured_data
from scripts import member_beta_preview

SLUG = "2026-12-18-busan-8r"
ARTICLE = f"/articles/{SLUG}#member-analysis"
ANALYSIS = f"/member/articles/{SLUG}"
CALLBACK = "/member/auth/callback"
LOGIN = f"/member/login?slug={SLUG}"
ACCOUNT = f"/member/account?slug={SLUG}"
REAUTH = LOGIN + "&reauth=yes"
START = "/member/auth/google"
START_EXISTING = START + "/login"
ORIGIN = "https://mapilog.test"
ORIGIN_HEADER = {"Origin": ORIGIN}
SESSION = "__Host-mapilog-member-session"
FLOW = "__Host-mapilog-member-flow"
PRIVATE_TEXT = "심층 해설 전용 원고"
REQUIRED_CHECKS = {"age_confirmed": "yes", "terms": "yes", "accept": "yes"}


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
def member_database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'members.sqlite3'}")
    member_store.create_test_schema(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def member_rows(member_database):
    def read_records():
        with member_database.connect() as connection:
            connection = connection.execution_options(
                schema_translate_map={member_store.SCHEMA: None},
            )
            return tuple(connection.execute(select(table)).all() for table in (
                member_store._accounts, member_store._policy_consents, member_store._sessions,
            ))

    return read_records


@pytest.fixture
def consent_records(member_rows):
    return lambda: member_rows()[1]


@pytest.fixture
def member_app(member_database, monkeypatch):
    time = [datetime(2026, 12, 17, tzinfo=UTC)]
    monkeypatch.setattr(member_store, "_utcnow", lambda: time[0])
    store = member_store.MemberStore(member_database)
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

    return application, google, time, reads, ready


def form_fields(response, action):
    assert response.status_code == 200
    form = BeautifulSoup(response.content, "html.parser").select_one(f'form[action="{action}"]')
    assert form is not None
    return {field["name"]: field.get("value", "") for field in form.select('input[type="hidden"]')}


def begin(client, login=LOGIN, *, action=START):
    login_page = client.get(login)
    fields = form_fields(login_page, action)
    form = BeautifulSoup(login_page.content, "html.parser").select_one(f'form[action="{action}"]')
    checks = form.select('input[type="checkbox"]')
    if fields.get("reauth") != "yes" and action == START:
        assert {check["name"]: check["value"] for check in checks} == REQUIRED_CHECKS
        assert all(check.has_attr("required") and not check.has_attr("checked") for check in checks)
        fields.update(REQUIRED_CHECKS)
    else:
        assert not checks
    response = client.post(action, data=fields, headers=ORIGIN_HEADER)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.netloc == "accounts.google.test"
    return parse_qs(location.query)["state"][0]


def provider_callback(client, state, **result):
    return client.get(CALLBACK + "?" + urlencode({"state": state, **result}))


def assert_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow"


def test_google_design_preview_keeps_both_actions_inactive():
    path = "/member/google-preview"
    with (
        member_beta_preview.preview_app() as app,
        TestClient(app, base_url=member_beta_preview.ORIGIN, follow_redirects=False) as client,
    ):
        response = client.get(path, params={"slug": SLUG})
        assert response.status_code == 200
        assert_private(response)
        dom = BeautifulSoup(response.content, "html.parser")
        forms = dom.select("form.beta-google-form")
        assert len(forms) == 2
        assert all(form["action"] == path and form.select_one("button[disabled]") for form in forms)
        assert all(form.select_one('input[name="csrf"]')["value"] == "" for form in forms)
        assert client.post(path).status_code == 405
        assert client.post(START).status_code == 404
        assert client.post(START_EXISTING).status_code == 404
        assert not client.cookies


def test_existing_login_has_no_checks_and_requires_a_registered_member(member_app, member_rows):
    make_app, google, _, _, _ = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        page = client.get(LOGIN)
        dom = BeautifulSoup(page.content, "html.parser")
        disclosure = dom.select_one(".beta-login-disclosure")
        assert "국외" in disclosure.get_text()
        assert {link["href"] for link in disclosure.select("a")} == {
            "/privacy#member-google", "/privacy#member-policy",
        }
        existing = dom.select_one(f'form[action="{START_EXISTING}"]')
        assert existing.select_one("button").get_text(strip=True) == "Google로 로그인"
        assert not existing.select('input[type="checkbox"]')
        assert "회원 여부와 최신 동의 내역을 확인합니다" in existing.get_text()
        signup = dom.select_one("details.beta-signup")
        assert not signup.has_attr("open")
        assert signup.select_one(f'form[action="{START}"]') is not None

        state = begin(client, action=START_EXISTING)
        failed = provider_callback(client, state, code="code")
        assert failed.headers["location"] == LOGIN
        assert failed.headers["referrer-policy"] == "no-referrer"
        assert_private(failed)
        assert SESSION not in client.cookies and FLOW not in client.cookies
        assert not any(member_rows())

        retry = client.get(LOGIN)
        assert "회원 가입 또는 최신 동의가 필요합니다" in retry.text
        assert BeautifulSoup(retry.content, "html.parser").select_one("details.beta-signup[open]")
        assert provider_callback(client, state, code="code").headers["location"] == "/articles"
        assert google.exchanges == ["code"]
        assert provider_callback(client, begin(client), code="code").headers["location"] == ARTICLE
        assert "data-member-sign-up" in client.get(ANALYSIS).text


def test_existing_login_requires_current_consent_without_modifying_records(
    member_app, member_rows, monkeypatch,
):
    make_app, _, time, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as first,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as returning,
    ):
        provider_callback(first, begin(first), code="code")
        initial_accounts, initial_consents, initial_sessions = member_rows()
        monkeypatch.setattr(member_policy, "PRIVACY_VERSION", "updated-privacy")
        monkeypatch.setattr(member_policy, "POLICY_VERSION", "updated-policy")
        time[0] += timedelta(seconds=1)
        state = begin(returning, action=START_EXISTING)
        old_consent = provider_callback(returning, state, code="code")
        assert old_consent.headers["location"] == LOGIN
        assert SESSION not in returning.cookies
        assert member_rows() == (initial_accounts, initial_consents, initial_sessions)
        assert provider_callback(returning, begin(returning), code="code").headers[
            "location"
        ] == ARTICLE
        accounts, consents, sessions = member_rows()
        assert accounts == initial_accounts
        assert initial_consents[0] in consents and len(consents) == 2
        assert any(row.privacy_version == "updated-privacy" for row in consents)
        assert initial_sessions[0] in sessions and len(sessions) == 2
        assert "data-member-sign-up" not in returning.get(ANALYSIS).text


def test_existing_login_scope_cannot_be_reused_to_sign_up(member_app, member_rows):
    make_app, google, _, _, _ = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        for source, target, changes in (
            (START_EXISTING, START, REQUIRED_CHECKS),
            (START, START_EXISTING, {}),
            (START_EXISTING, START_EXISTING, {"slug": ""}),
        ):
            fields = form_fields(client.get(LOGIN), source)
            response = client.post(target, data={**fields, **changes}, headers=ORIGIN_HEADER)
            assert response.headers["location"] in {ARTICLE, "/member/login"}
        fields = form_fields(client.get(LOGIN), START_EXISTING)
        assert client.post(START_EXISTING, data=fields).status_code == 403
        assert not google.authorizations

        state = begin(client, action=START_EXISTING)
        flow_cookie = client.cookies[FLOW]
        _, separator, browser = flow_cookie.partition(".")
        for other_mode in (member_login._LOGIN_MODE, member_login._REAUTH_MODE):
            client.cookies.set(
                FLOW, other_mode + separator + browser, domain="mapilog.test", path="/",
            )
            assert provider_callback(client, state, code="code").headers["location"] == "/articles"
        assert not google.exchanges
        client.cookies.set(FLOW, flow_cookie, domain="mapilog.test", path="/")
        assert provider_callback(client, state, code="code").headers["location"] == LOGIN
        assert SESSION not in client.cookies and not any(member_rows())


def test_google_sign_in_is_bound_to_browser_and_shared_across_workers(member_app, consent_records):
    make_app, google, time, reads, _ = member_app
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
        assert not consent_records()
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
        (consent,) = consent_records()
        assert (consent.terms_version, consent.privacy_version, consent.age_version) == (
            member_policy.TERMS_VERSION, member_policy.PRIVACY_VERSION, member_policy.AGE_VERSION,
        )
        assert consent.accepted_at == time[0].replace(tzinfo=None)
        assert provider_callback(starter, state, code="code").headers["location"] == "/articles"
        assert google.exchanges == ["code"]
        assert starter.get(ANALYSIS).status_code == 401

        member = other.get(ANALYSIS)
        assert member.status_code == 200
        assert PRIVATE_TEXT in member.text
        assert "data-member-sign-up" in member.text
        assert "data-member-sign-up" not in other.get(ANALYSIS).text


@pytest.mark.parametrize("result", [{"error": "access_denied"}, {"code": "invalid-code"}])
def test_failed_google_flow_returns_to_public_article_and_cannot_be_replayed(
    member_app, consent_records, result,
):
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
        assert not consent_records()


def test_google_start_requires_intent_valid_origin_and_ready_article(member_app):
    make_app, google, time, _, ready = member_app
    with TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client:
        fields = form_fields(client.get(LOGIN), START)
        agreed = {**fields, **REQUIRED_CHECKS}
        bad_slug = {**agreed, "slug": "https://redirect.test"}
        unknown_article = client.post(START, data=bad_slug, headers=ORIGIN_HEADER)
        assert unknown_article.headers["location"] == "/articles"
        assert client.post(START, data=agreed).status_code == 403
        assert client.post(START, data=agreed, headers={
            **ORIGIN_HEADER, "Host": "another.test",
        }).status_code == 400
        duplicate = urlencode([*fields.items(), ("terms", "yes"), ("terms", "yes")])
        assert client.post(START, content=duplicate, headers={
            **ORIGIN_HEADER, "Content-Type": "application/x-www-form-urlencoded",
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
def test_google_start_requires_each_confirmation_independently(
    member_app, user_agent,
):
    make_app, google, _, _, _ = member_app
    with TestClient(
        make_app(), base_url=ORIGIN, follow_redirects=False, headers={"User-Agent": user_agent},
    ) as client:
        for absent in REQUIRED_CHECKS:
            page = client.get(LOGIN)
            fields = form_fields(page, START)
            assert "만 19세 생일부터" in page.text
            assert 'href="/privacy#rights"' in page.text
            dom = BeautifulSoup(page.content, "html.parser")
            for href in ("/terms", "/privacy#member-policy"):
                link = dom.select_one(f'form a[href="{href}"][target="_blank"]')
                assert link and "새 탭" in link.get_text() and "noopener" in link["rel"]
            checks = {name: value for name, value in REQUIRED_CHECKS.items() if name != absent}
            rejected = client.post(START, data={**fields, **checks}, headers=ORIGIN_HEADER)
            assert rejected.headers["location"] == ARTICLE
        assert not google.authorizations
        assert not google.exchanges
        assert SESSION not in client.cookies
        begin(client)


@pytest.mark.parametrize(("legacy_release", "action"), [
    (True, START), (False, START), (False, START_EXISTING),
])
def test_old_policy_login_form_and_pending_flow_are_rejected(
    member_app, consent_records, monkeypatch, legacy_release, action,
):
    make_app, google, _, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as form_client,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as callback_client,
    ):
        with monkeypatch.context() as legacy:
            if legacy_release:
                legacy.setattr(member_login, "_LOGIN_MODE", "login-age-19-v1")
                legacy.setattr(member_login, "_flow_scope", lambda mode: mode)
            else:
                legacy.setattr(member_policy, "POLICY_VERSION", "prior-policy-version")
            old_form = form_fields(form_client.get(LOGIN), action)
            old_state = begin(callback_client, action=action)

        checks = REQUIRED_CHECKS if action == START else {}
        rejected = form_client.post(
            action, data={**old_form, **checks}, headers=ORIGIN_HEADER,
        )
        assert rejected.headers["location"] == ARTICLE
        assert list(google.authorizations) == [old_state]
        assert provider_callback(callback_client, old_state, code="code").headers["location"] == (
            "/articles"
        )
        assert not google.exchanges
        assert SESSION not in callback_client.cookies
        assert not consent_records()


def test_withdrawal_requires_recent_same_account_and_explicit_confirmation(
    member_app, consent_records, monkeypatch,
):
    make_app, _, time, _, _ = member_app
    with (
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as client,
        TestClient(make_app(), base_url=ORIGIN, follow_redirects=False) as other,
    ):
        assert provider_callback(client, begin(client, "/member/login"), code="code").headers[
            "location"
        ] == "/member/account"
        initial_consents = consent_records()
        time[0] += timedelta(seconds=1)
        same_user = provider_callback(other, begin(other, action=START_EXISTING), code="code")
        assert same_user.headers["location"] == ARTICLE
        assert len(initial_consents) == 1 and consent_records() == initial_consents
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

        pending = begin(client, REAUTH)
        monkeypatch.setattr(member_policy, "TERMS_VERSION", "updated-terms")
        monkeypatch.setattr(member_policy, "POLICY_VERSION", "updated-policy")
        renewed = provider_callback(client, pending, code="code")
        assert renewed.headers["location"] == ACCOUNT
        assert consent_records() == initial_consents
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
        assert not consent_records()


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
        provider_callback(rotated, begin(rotated, action=START_EXISTING), code="code")
        article = rotated.get(ANALYSIS)
        assert PRIVATE_TEXT in article.text
        assert "data-member-sign-up" not in article.text

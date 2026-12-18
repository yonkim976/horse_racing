"""Operator rehearsal boundaries with local storage and mocked identity providers."""

import json
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from horse_racing.config import Settings
from horse_racing.db.base import Base
from horse_racing.db.models import RaceArticle
from horse_racing.web import article_admin, member_runtime, member_store
from horse_racing.web.app import create_app
from horse_racing.web.article_admin_auth import ArticleAdminAuth
from horse_racing.web.database import create_web_session_factory

SITE = member_runtime.SITE
ORIGIN = {"Origin": SITE}
OPERATOR_FLAG = "MAPILOG_MEMBER_OPERATOR_TEST"
PUBLIC_FLAG = "MAPILOG_MEMBER_ENABLED"
ADMIN_SESSION = "__Host-mapilog-article-session"
OPERATOR_SESSION = "__Host-mapilog-member-operator-session"
OPERATOR_FLOW = "__Host-mapilog-member-operator-flow"
PUBLIC_SESSION = "__Host-mapilog-member-session"
ADMIN_A = "9512591c-6843-46fb-84ea-19b916444e61"
ADMIN_B = "afba0471-21a4-48b2-80a9-283c62b269c5"
OTHER = "aaee6c08-a492-4e76-9b88-b2b10dd71ba9"
GOOGLE_SUBJECTS = {"admin-a": "100001", "admin-b": "100002", "other": "100003"}
LOGIN = "/member/login"
ACCOUNT = "/member/account"
START = "/member/auth/google"
START_EXISTING = START + "/login"
CALLBACK = "/member/auth/callback"
WITHDRAW = "/member/withdraw"
ARTICLE = "/articles/2026-11-27-busan-1r"
ARTICLE_FIXTURE = (
    Path(__file__).resolve().parents[1] / "src/horse_racing/web/data/race_articles"
    / "2026-11-27-busan-1r.json"
)


class FakeGoogle:
    def __init__(self):
        self.exchanges = []

    def authorization_url(self, *, state, nonce, verifier):
        return f"https://accounts.google.test/authorize?state={state}"

    def exchange(self, *, code, nonce, verifier):
        self.exchanges.append(code)
        return GOOGLE_SUBJECTS[code]


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    public_url = f"sqlite:///{tmp_path / 'public.sqlite3'}"
    writer_engine = create_engine(public_url)
    with writer_engine.begin() as connection:
        Base.metadata.create_all(connection)
        article = json.loads(ARTICLE_FIXTURE.read_text(encoding="utf-8"))
        connection.execute(RaceArticle.__table__.insert().values(
            slug=article["slug"], race_date=date(2026, 11, 27), content=article,
        ))
    writer_engine.dispose()
    public_sessions = create_web_session_factory(public_url)
    public_engine = public_sessions.kw["bind"]
    monkeypatch.setenv(OPERATOR_FLAG, "1")
    monkeypatch.setenv(PUBLIC_FLAG, "0")
    monkeypatch.delenv("MAPILOG_MEMBER_CONTENT_DIR", raising=False)
    monkeypatch.delenv("MAPILOG_EDITORIAL_SQLITE_PATH", raising=False)
    monkeypatch.setenv("MAPILOG_EDITORIAL_ENABLED", "0")
    monkeypatch.setenv("MAPILOG_MEMBER_GOOGLE_CLIENT_ID", "123-example.apps.googleusercontent.com")
    monkeypatch.setenv("MAPILOG_MEMBER_GOOGLE_CLIENT_SECRET", "synthetic-client-secret")
    monkeypatch.setenv("MAPILOG_MEMBER_SECRET_HEX", bytes(range(32)).hex())
    monkeypatch.setenv("MAPILOG_MEMBER_SUBJECT_KEY_HEX", bytes(range(32, 64)).hex())
    settings = Settings(
        _env_file=None, article_admin_origin=SITE, article_admin_supabase_url="https://auth.test",
        article_admin_supabase_key="sb_publishable_fake",
        article_admin_user_ids=f"{ADMIN_A},{ADMIN_B}",
        article_writer_database_url=public_url, feedback_database_url=None, web_database_url=None,
    )
    monkeypatch.setattr(article_admin, "get_settings", lambda: settings)
    monkeypatch.setattr(member_runtime, "get_settings", lambda: settings)
    member_engine = create_engine(f"sqlite:///{tmp_path / 'member.sqlite3'}")
    member_store.create_test_schema(member_engine)
    monkeypatch.setattr(member_runtime, "member_engine", lambda: member_engine)
    google = FakeGoogle()
    monkeypatch.setattr(member_runtime, "GoogleOIDC", lambda *args: google)
    admin_ids = {"admin-a": ADMIN_A, "admin-b": ADMIN_B, "other": OTHER}

    def upstream(self, method, path, *, token="", **kwargs):
        request = httpx.Request(method, self.api_url + path)
        if (method, path) == ("POST", "/token?grant_type=pkce"):
            return httpx.Response(200, request=request, json={
                "access_token": kwargs["json"]["auth_code"], "expires_in": 3600,
            })
        assert (method, path) == ("GET", "/user")
        if token == "outage":
            return httpx.Response(500, request=request)
        if token not in admin_ids:
            return httpx.Response(401, request=request)
        subject = GOOGLE_SUBJECTS[token]
        return httpx.Response(200, request=request, json={
            "id": admin_ids[token],
            "is_anonymous": False,
            "identities": [
                {"provider": "google", "id": subject, "identity_data": {"sub": subject}},
            ],
        })

    monkeypatch.setattr(ArticleAdminAuth, "request", upstream)

    @contextmanager
    def client():
        with TestClient(
            create_app(public_sessions), base_url=SITE, follow_redirects=False,
        ) as current:
            yield current

    def member_rows():
        with member_engine.connect().execution_options(
            schema_translate_map={member_store.SCHEMA: None},
        ) as connection:
            return tuple(
                connection.execute(select(table)).all()
                for table in (member_store._accounts, member_store._policy_consents,
                              member_store._sessions)
            )

    try:
        yield client, member_rows, google
    finally:
        member_engine.dispose()
        public_engine.dispose()


def login_admin(client, code="admin-a"):
    assert client.post("/admin/auth/google", headers=ORIGIN).status_code == 303
    return client.get("/admin/auth/callback", params={"code": code})


def form_fields(page, action):
    assert page.status_code == 200
    form = BeautifulSoup(page.content, "html.parser").select_one(f'form[action="{action}"]')
    assert form is not None
    return {field["name"]: field["value"] for field in form.select("input[type=hidden]")}


def start_google(client, action=START):
    fields = form_fields(client.get(LOGIN), action)
    if action == START:
        fields.update(terms="yes", accept="yes", age_confirmed="yes")
    response = client.post(action, headers=ORIGIN, data=fields)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.hostname == "accounts.google.test"
    return parse_qs(location.query)["state"][0]


def mock_google_callback(client, state, code="admin-a"):
    return client.get(CALLBACK, params={"state": state, "code": code})


def set_cookie(client, name, value):
    client.cookies.set(name, value, domain="mapilog.xyz", path="/")


def test_public_and_unverified_requests_cannot_reach_rehearsal(rehearsal):
    make_client, rows, google = rehearsal
    with make_client() as client:
        assert client.get("/admin/articles").headers["location"] == "/admin/login"
        for method, path in [
            ("GET", LOGIN), ("GET", CALLBACK), ("GET", ACCOUNT), ("POST", START),
            ("POST", START_EXISTING), ("POST", WITHDRAW), ("POST", "/member/logout"),
        ]:
            assert client.request(method, path, headers=ORIGIN).status_code == 404
        assert client.get(
            LOGIN, headers={**ORIGIN, "Authorization": "Bearer admin-a"},
            params={"subject": GOOGLE_SUBJECTS["admin-a"]},
        ).status_code == 404
        set_cookie(client, ADMIN_SESSION, "other")
        assert client.get(LOGIN).status_code == 404
        set_cookie(client, ADMIN_SESSION, "outage")
        assert client.get(LOGIN).status_code == 503
        assert login_admin(client).headers["location"] == "/admin/articles"
        assert 'href="/member/login"' in client.get("/admin/articles").text
        page = client.get(LOGIN)
        assert page.status_code == 200
        assert "data-container=" not in page.text
        guide = client.get("/guide")
        assert guide.status_code == 200
        assert 'href="/member/account"' not in guide.text
        article = client.get(ARTICLE)
        assert article.status_code == 200
        assert 'id="member-analysis"' not in article.text
        assert client.get("/member" + ARTICLE).status_code == 404
        assert not any(rows()) and not google.exchanges


@pytest.mark.parametrize("action", [START, START_EXISTING])
def test_mismatched_member_google_account_writes_nothing(rehearsal, action):
    make_client, rows, google = rehearsal
    with make_client() as client:
        login_admin(client)
        response = mock_google_callback(client, start_google(client, action), "admin-b")
        assert response.headers["location"] == LOGIN
        assert OPERATOR_SESSION not in client.cookies
        assert not any(rows())
        assert google.exchanges == ["admin-b"]
        assert "다시 시도해 주세요" in client.get(LOGIN).text


@pytest.mark.parametrize("next_session", [None, "expired", "admin-b"])
@pytest.mark.parametrize("action", [START, START_EXISTING])
def test_callback_checks_current_admin_and_is_bound_to_starting_identity(
    rehearsal, next_session, action,
):
    make_client, rows, google = rehearsal
    with make_client() as client:
        login_admin(client)
        state = start_google(client, action)
        if next_session is None:
            client.cookies.delete(ADMIN_SESSION, domain="mapilog.xyz", path="/")
        else:
            set_cookie(client, ADMIN_SESSION, next_session)
        response = mock_google_callback(client, state)
        assert response.status_code == (303 if next_session == "admin-b" else 404)
        assert OPERATOR_SESSION not in client.cookies
        assert not any(rows()) and not google.exchanges


def test_test_account_withdrawal_leaves_public_account_and_cookie_untouched(rehearsal, monkeypatch):
    make_client, rows, _ = rehearsal
    with monkeypatch.context() as flags:
        flags.setenv(OPERATOR_FLAG, "0")
        flags.setenv(PUBLIC_FLAG, "1")
        with make_client() as public:
            assert mock_google_callback(public, start_google(public)).headers["location"] == ACCOUNT
            public_cookie = public.cookies[PUBLIC_SESSION]
    public_rows = rows()
    with make_client() as operator:
        login_admin(operator)
        set_cookie(operator, PUBLIC_SESSION, public_cookie)
        set_cookie(operator, OPERATOR_SESSION, public_cookie)
        assert operator.get(ACCOUNT).headers["location"].startswith(LOGIN)
        operator.cookies.delete(OPERATOR_SESSION, domain="mapilog.xyz", path="/")
        state = start_google(operator)
        assert OPERATOR_FLOW in operator.cookies
        response = mock_google_callback(operator, state)
        assert response.headers["location"] == ACCOUNT
        operator_cookie = operator.cookies[OPERATOR_SESSION]
        assert "HttpOnly" in response.headers["set-cookie"]
        assert len(rows()[0]) == len(rows()[1]) == len(rows()[2]) == 2

        with monkeypatch.context() as flags:
            flags.setenv(OPERATOR_FLAG, "0")
            flags.setenv(PUBLIC_FLAG, "1")
            with make_client() as public:
                set_cookie(public, OPERATOR_SESSION, operator_cookie)
                set_cookie(public, PUBLIC_SESSION, operator_cookie)
                assert public.get(ACCOUNT).headers["location"].startswith(LOGIN)

        set_cookie(operator, ADMIN_SESSION, "admin-b")
        assert operator.get(ACCOUNT).headers["location"].startswith(LOGIN)
        set_cookie(operator, ADMIN_SESSION, "admin-a")
        fields = form_fields(operator.get(ACCOUNT), WITHDRAW)
        withdrawn = operator.post(WITHDRAW, headers=ORIGIN, data={**fields, "confirm": "yes"})
        assert withdrawn.headers["location"] == "/admin/articles"
        assert OPERATOR_SESSION not in operator.cookies
        assert operator.cookies[PUBLIC_SESSION] == public_cookie
        assert rows() == public_rows

    monkeypatch.setenv(OPERATOR_FLAG, "0")
    monkeypatch.setenv(PUBLIC_FLAG, "1")
    with make_client() as public:
        set_cookie(public, PUBLIC_SESSION, public_cookie)
        assert public.get(ACCOUNT).status_code == 200


def test_disabled_conflicting_and_unconfigured_modes(rehearsal, monkeypatch):
    make_client, _, _ = rehearsal
    with monkeypatch.context() as flags:
        flags.delenv(OPERATOR_FLAG)
        with make_client() as disabled:
            assert disabled.get(LOGIN).status_code == 404
    with monkeypatch.context() as flags:
        flags.setenv(PUBLIC_FLAG, "1")
        with pytest.raises(ValueError, match="cannot be combined"), make_client():
            pass
    with monkeypatch.context() as flags:
        flags.setenv("MAPILOG_MEMBER_CONTENT_DIR", "/synthetic-content")
        with pytest.raises(ValueError, match="without member content"), make_client():
            pass
    monkeypatch.setattr(member_runtime, "get_settings", lambda: Settings(
        _env_file=None, article_admin_origin=None, article_admin_supabase_url=None,
    ))
    with pytest.raises(ValueError, match="secure admin auth"), make_client():
        pass


def test_operator_relogin_reauthentication_and_cleanup(rehearsal, monkeypatch):
    make_client, rows, _ = rehearsal
    with make_client() as client:
        login_admin(client)
        assert "운영자 전용 사전 테스트" in client.get(LOGIN).text
        assert "회원가입 사전 테스트" not in client.get("/privacy").text
        assert mock_google_callback(client, start_google(client)).headers["location"] == ACCOUNT
        first_account, first_consent, _ = rows()
        assert len(first_account) == len(first_consent) == 1
        logout = "/member/logout"
        fields = form_fields(client.get(ACCOUNT), logout)
        result = client.post(logout, headers=ORIGIN, data=fields)
        assert result.headers["location"] == "/admin/articles"
        assert OPERATOR_SESSION not in client.cookies
        assert rows() == (first_account, first_consent, [])
        assert mock_google_callback(client, start_google(client, START_EXISTING)).headers[
            "location"
        ] == ACCOUNT
        assert rows()[:2] == (first_account, first_consent)
        stale = form_fields(client.get(ACCOUNT), WITHDRAW)
        future = member_store._utcnow() + timedelta(minutes=11)
        monkeypatch.setattr(member_store, "_utcnow", lambda: future)
        retry = client.post(WITHDRAW, headers=ORIGIN, data={**stale, "confirm": "yes"})
        assert retry.headers["location"].endswith("reauth=yes")
        fields = form_fields(client.get(retry.headers["location"]), START)
        started = client.post(START, headers=ORIGIN, data=fields)
        state = parse_qs(urlsplit(started.headers["location"]).query)["state"][0]
        assert mock_google_callback(client, state).headers["location"] == ACCOUNT
        assert rows()[:2] == (first_account, first_consent)
        fields = form_fields(client.get(ACCOUNT), WITHDRAW)
        client.post(WITHDRAW, headers=ORIGIN, data={**fields, "confirm": "yes"})
        assert not any(rows())
        assert client.get("/admin/articles").status_code == 200

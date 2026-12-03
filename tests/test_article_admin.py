import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from horse_racing.config import Settings
from horse_racing.db.base import Base
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import RaceArticle
from horse_racing.web import article_admin
from horse_racing.web.app import create_app
from horse_racing.web.article_admin_auth import ArticleAdminAuth
from horse_racing.web.database import create_web_session_factory

ORIGIN = "https://mapilog.xyz"
ORIGIN_HEADER = {"origin": ORIGIN}
OPERATOR = "9512591c-6843-46fb-84ea-19b916444e61"
SESSION_COOKIE = "__Host-mapilog-article-session"
FLOW_COOKIE = "__Host-mapilog-article-pkce"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'articles.sqlite3'}"
    engine = create_engine_for_url(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(
        article_admin_origin=ORIGIN, article_admin_supabase_url="https://auth.example.test",
        article_admin_supabase_key="sb_publishable_test", article_admin_user_ids=OPERATOR,
        article_writer_database_url=database_url,
    )
    monkeypatch.setattr(article_admin, "get_settings", lambda: settings)
    exchanged = []

    def auth_request(self, method, path, *, token="", **options):
        if (method, path) == ("POST", "/token?grant_type=pkce"):
            exchanged.append(options["json"])
            return httpx.Response(200, json={
                "access_token": options["json"]["auth_code"], "expires_in": 3600,
                "refresh_token": "never-store-this",
            }, request=httpx.Request(method, self.api_url + path))
        if (method, path) == ("GET", "/user"):
            return httpx.Response(200, json={
                "id": OPERATOR if token != "other" else "afba0471-21a4-48b2-80a9-283c62b269c5",
                "identities": [{"provider": "email" if token == "email" else "google"}],
                "user_metadata": {"role": "admin"},
            }, request=httpx.Request(method, self.api_url + path))
        assert (method, path) == ("POST", "/logout?scope=local")
        return httpx.Response(204)

    monkeypatch.setattr(ArticleAdminAuth, "request", auth_request)
    with TestClient(
        create_app(create_web_session_factory(database_url)), base_url=ORIGIN,
        follow_redirects=False,
    ) as client:
        yield client, sessionmaker(bind=engine), exchanged


def login(client, code="operator"):
    start = client.post("/admin/auth/google", headers=ORIGIN_HEADER)
    assert start.status_code == 303
    assert urlsplit(start.headers["location"]).hostname == "auth.example.test"
    options = parse_qs(urlsplit(start.headers["location"]).query)
    verifier = client.cookies[FLOW_COOKIE]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert options["code_challenge"] == [challenge.decode().rstrip("=")]
    assert options["redirect_to"] == [f"{ORIGIN}/admin/auth/callback"]
    assert options["provider"] == ["google"]
    assert "HttpOnly" in start.headers["set-cookie"]
    return client.get("/admin/auth/callback", params={"code": code})


def fields(response):
    page = BeautifulSoup(response.content, "html.parser")
    return {
        key: page.select_one(f'#editor input[name="{key}"]')["value"]
        for key in ("csrf", "revision")
    }


def test_google_pkce_and_server_side_operator_permission(admin):
    client, _, exchanged = admin
    response = client.get("/admin/articles")
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"
    assert response.headers["cache-control"] == "private, no-store"
    assert "noindex" in response.headers["x-robots-tag"]
    assert client.get("/admin/login").headers["referrer-policy"] == "same-origin"
    assert client.post("/admin/auth/google").status_code == 403
    assert client.get("/admin/auth/callback?code=operator").headers["location"].endswith("retry")
    assert not exchanged

    for code in ("other", "email"):
        assert login(client, code).headers["location"].endswith("denied")
        assert SESSION_COOKIE not in client.cookies
        assert FLOW_COOKIE not in client.cookies
    response = login(client)
    assert response.headers["location"] == "/admin/articles"
    session = response.headers.get_list("set-cookie")[1]
    assert "Secure" in session and "HttpOnly" in session and "SameSite=lax" in session
    assert "never-store-this" not in session
    assert FLOW_COOKIE not in client.cookies
    assert client.get("/admin/articles").status_code == 200
    editor = client.get("/admin/articles/new")
    csrf = fields(editor)["csrf"]
    for value, status in (("bad", 403), (csrf, 303)):
        response = client.post("/admin/logout", headers=ORIGIN_HEADER, data={"csrf": value})
        assert response.status_code == status
    assert SESSION_COOKIE not in client.cookies
    assert client.get("/admin/articles/new").headers["location"] == "/admin/login"


def test_preview_publish_and_edit_share_public_markup_and_database(admin):
    client, database, _ = admin
    login(client)
    new = "/admin/articles/new"
    article = json.loads(Path(
        "src/horse_racing/web/data/race_articles/2026-11-27-busan-1r.json"
    ).read_bytes())
    article["title"] = "운영자 샘플 <script>"
    slug = article["slug"]
    public = f"/articles/{slug}"
    payload = {**fields(client.get(new)), "document": json.dumps(article), "action": "preview"}
    cross_site = client.post(new, headers={"origin": "https://other.test"}, data=payload)
    assert cross_site.status_code == 403
    wrong_token = client.post(new, headers=ORIGIN_HEADER, data={**payload, "csrf": "wrong"})
    assert wrong_token.status_code == 403
    invalid = {**article, "description": "검빛 인기도"}
    response = client.post(new, headers=ORIGIN_HEADER, data={
        **payload, "document": json.dumps(invalid), "action": "publish",
    })
    assert response.status_code == 422
    assert "외부 명칭" in response.text
    preview = client.post(new, headers=ORIGIN_HEADER, data=payload)
    assert preview.status_code == 200
    assert "&lt;script&gt;" in preview.text
    assert client.get(public).status_code == 404
    with database() as session:
        assert session.get(RaceArticle, slug) is None

    result = client.post(new, headers=ORIGIN_HEADER, data={**payload, "action": "publish"})
    assert result.headers["location"] == f"/admin/articles?saved={slug}"
    published = BeautifulSoup(client.get(public).content, "html.parser")
    rendered = BeautifulSoup(preview.content, "html.parser")
    assert published.select_one("#summary") == rendered.select_one("#summary")
    assert "&lt;script&gt;" in client.get(public).text

    edit = f"/admin/articles/{slug}/edit"
    existing = client.get(edit)
    assert json.loads(BeautifulSoup(existing.content, "html.parser").select_one(
        "#article-draft"
    ).string) == article
    update = {**article, "title": "수정한 분석글"}
    editor_fields = fields(existing)
    for proposed, expected in ((update, 303), (update, 303), (article, 409)):
        saved = client.post(edit, headers=ORIGIN_HEADER, data={
            **editor_fields, "document": json.dumps(proposed), "action": "publish",
        })
        assert saved.status_code == expected
    with database() as session:
        assert session.get(RaceArticle, slug).content == update

import base64
import hashlib
import json
from copy import deepcopy
from datetime import date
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
from horse_racing.db.models import Horse, Jockey, Race, RaceArticle, Racecourse, RaceEntry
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


def test_editor_race_card_requires_operator_and_reads_entry_values(admin):
    client, database, _ = admin
    params = {"race_date": "2026-12-11", "race": "부산 1R"}
    url = "/admin/articles/race-card"
    assert client.get(url, params=params).status_code == 303
    login(client)
    assert client.get(url, params=params).json() == {}
    with database.begin() as session:
        session.add(RaceEntry(
            race=Race(racecourse=Racecourse(kra_meet_code=3, code="busan", name_ko="부산"),
                      race_date_local=date(2026, 12, 11), race_number=1, distance_m=1200),
            horse=Horse(kra_horse_id="901", name_ko="싱크러시", origin_country="한국",
                        birth_date=date(2024, 5, 3), sex="암말"),
            jockey=Jockey(kra_jockey_id="301", name_ko="서승운"),
            horse_number=2, carried_weight_kg=54,
        ))
    response = client.get(url, params=params)
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "2": {
            "name": "싱크러시", "profile": "한 2 암", "race_day": ["기수 서승운", "부중 54kg"],
            "previous_changes": [], "notices": [],
        },
    }
    assert client.get(url, params={**params, "race": "부산 2R"}).json() == {}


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
    editor = BeautifulSoup(client.get(new).content, "html.parser")
    import_form = editor.select_one("#article-import")
    assert import_form["action"] == new + "#preview"
    assert import_form.select_one('input[type="file"]')["accept"] == ".json,application/json"
    payload = {
        node["name"]: node.get("value", "") for node in import_form.select("input[name]")
    }
    assert payload["action"] == "preview"
    payload["document"] = json.dumps(article)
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


def test_structured_recommendations_preview_and_publish_seven_horses(admin):
    client, _, _ = admin
    login(client)
    editor_path = "/admin/articles/new"
    editor = BeautifulSoup(client.get(editor_path).content, "html.parser")
    race_types = json.loads(editor.select_one("#article-race-types").string)
    assert len(race_types) == 4 and "우승권 혼전" in race_types
    form = fields(client.get(editor_path))
    article = json.loads(Path("docs/race_article_recommendation_example.json").read_bytes())

    def submit(document, action="preview"):
        return client.post(editor_path, headers=ORIGIN_HEADER, data={
            **form, "document": json.dumps(document), "action": action,
        })

    example = submit(article)
    assert example.status_code == 200
    example_page = BeautifulSoup(example.content, "html.parser")
    assert example_page.select_one('#additional-picks a[href="#horse-7"]').get_text(
        " ", strip=True,
    ) == "7 고트맨"
    assert "최종 5두 + 1" not in example.text
    with_two = deepcopy(article)
    with_two["recommendation"]["extras"].append({"number": "6", "text": "두 번째 추가마 예시"})
    preview = submit(with_two)
    assert preview.status_code == 200
    page = BeautifulSoup(preview.content, "html.parser")
    assert [element['id'] for element in page.select(
        '#race-type, #pace, #picks, #additional-picks',
    )] == ['race-type', 'pace', 'picks', 'additional-picks']
    assert [n.get_text(strip=True) for n in page.select('#pace dt')] == ['초반', '중반', '직선']
    assert [link['href'] for link in page.select('#picks [data-article-horse-link]')] == [
        '#horse-10', '#horse-8', '#horse-3', '#horse-9', '#horse-11',
    ]
    additional_links = page.select('#additional-picks [data-article-horse-link]')
    assert [link['href'] for link in additional_links] == ['#horse-7', '#horse-6']
    assert not page.select('.race-article-final-order')
    assert page.select_one('#picks .race-article-reference-links a')['href'].startswith(
        'https://race.kra.co.kr/',
    )

    result = submit(with_two, action="publish")
    assert result.status_code == 303
    public = f"/articles/{article['slug']}"
    published = BeautifulSoup(client.get(public).content, "html.parser")
    assert published.select_one('#picks') == page.select_one('#picks')
    archive = BeautifulSoup(client.get('/articles').content, "html.parser")
    card = archive.select_one(f'a.race-articles-card[href="{public}"]')
    assert [len(group.select('li')) for group in card.select('.race-articles-picks')] == [5, 2]


@pytest.mark.parametrize("invalid", ["duplicate", "one_center", "three_extras", "unsafe_source"])
def test_structured_recommendations_reject_invalid_submission(admin, invalid):
    client, database, _ = admin
    login(client)
    editor_path = "/admin/articles/new"
    draft = json.loads(Path("docs/race_article_recommendation_example.json").read_bytes())
    recommendation = draft["recommendation"]
    if invalid == "duplicate":
        recommendation["extras"][0]["number"] = recommendation["final"][0]["number"]
    elif invalid == "one_center":
        recommendation["final"][1].pop("center")
        recommendation["extras"].append({"number": "6", "text": "두 번째 추가마 예시"})
    elif invalid == "three_extras":
        recommendation["extras"].extend([
            {"number": "6", "text": "두 번째 추가마 예시"},
            {"number": "5", "text": "세 번째 추가마 예시"},
        ])
    else:
        recommendation["final"][0]["sources"][0]["url"] = "javascript:alert(1)"
    response = client.post(editor_path, headers=ORIGIN_HEADER, data={
        **fields(client.get(editor_path)), "document": json.dumps(draft), "action": "publish",
    })
    assert response.status_code == 422
    with database() as session:
        assert session.get(RaceArticle, draft["slug"]) is None

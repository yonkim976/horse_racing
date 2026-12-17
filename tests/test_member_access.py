import json
from shutil import copytree

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from scripts import member_beta_preview as preview

SLUG = "2026-12-18-busan-8r"
PUBLIC = f"/articles/{SLUG}"
RETURN = PUBLIC + "#member-analysis"
PRIVATE = f"/member/articles/{SLUG}"
LOGIN = f"/member/login?slug={SLUG}"
ORIGIN = {"Origin": preview.ORIGIN}


@pytest.fixture
def beta(tmp_path, monkeypatch):
    directory = tmp_path / "member_beta"
    copytree(preview.EXAMPLE_DIR, directory)
    manuscript = json.loads((directory / "member.json").read_text())
    private_text = manuscript["sections"]["judgment"]
    private_reads = []
    read_json = preview.read_json

    def track_read(path):
        if path.name == "member.json":
            private_reads.append(path)
        return read_json(path)

    monkeypatch.setattr(preview, "read_json", track_read)
    # These addresses must be ignored while the normal app initializes.
    monkeypatch.setenv("HORSE_RACING_DATABASE_URL", "postgresql://invalid.example/testing")
    monkeypatch.setenv("MAPILOG_EDITORIAL_SQLITE_PATH", "/file-not-used-by-preview")
    with preview.preview_app(directory) as app:
        with TestClient(app, base_url=preview.ORIGIN, follow_redirects=False) as client:
            yield app, client, directory, private_text, private_reads


def form_fields(response, action):
    page = BeautifulSoup(response.content, "html.parser")
    form = page.select_one(f'form[action="{action}"]')
    assert form is not None
    return {field["name"]: field.get("value", "") for field in form.select('input[type="hidden"]')}


def sign_in(client):
    response = client.get(LOGIN)
    assert response.status_code == 200
    fields = form_fields(response, "/member/auth/preview")
    result = client.post("/member/auth/preview", data=fields, headers=ORIGIN)
    assert result.status_code == 303
    assert result.headers["location"] == RETURN
    assert preview.SESSION_COOKIE in client.cookies
    return result


def assert_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow"
    assert response.headers.get("x-mapilog-cache") != "HIT"


def test_member_login_pages_keep_manual_cookie_settings(beta):
    _, client, _, _, _ = beta
    for path in (LOGIN, f"/member/google-preview?slug={SLUG}", PUBLIC):
        response = client.get(path, headers={"User-Agent": "Mozilla/5.0 iPhone"})
        assert response.status_code == 200
        page = BeautifulSoup(response.content, "html.parser")
        script = page.select_one('script[src*="analytics-consent.js"]')
        assert script.has_attr("data-suppress-notice") == path.startswith("/member/")
        assert not script.has_attr("data-container")
        assert page.select_one("footer [data-stats-open]")
        assert page.select_one("#stats-dialog")


def test_member_return_and_cache_boundaries(beta):
    app, client, _, private_text, reads = beta
    guest = client.get(PRIVATE)
    assert guest.status_code == 401
    assert LOGIN in guest.text
    assert private_text not in guest.text
    assert reads == []
    assert_private(guest)
    login = sign_in(client)
    assert_private(login)
    assert "HttpOnly" in login.headers["set-cookie"]

    response = client.get(PUBLIC)
    assert response.status_code == 200
    assert 'id="member-analysis"' in response.text
    assert private_text not in response.text
    assert "data-container=" not in response.text
    csp = response.headers.get_list("Content-Security-Policy")
    assert any("connect-src 'self'; script-src 'self' 'unsafe-inline'" in policy for policy in csp)
    member = client.get(PRIVATE)
    assert member.status_code == 200
    assert private_text in member.text
    assert "data-member-sign-up" in member.text
    assert len(reads) == 1
    assert_private(member)
    assert client.get("/admin/articles").status_code in {303, 503}

    with TestClient(app, base_url=preview.ORIGIN, follow_redirects=False) as guest_client:
        assert_private(guest_client.get(PRIVATE))
        for url in (
            PUBLIC, "/articles", "/", f"/api/articles/{SLUG}/runners", "/sitemaps/articles.xml",
        ):
            result = guest_client.get(url)
            assert private_text not in result.text
            assert result.headers["x-robots-tag"] == "noindex, nofollow"
        assert len(reads) == 1
        assert guest_client.get(PRIVATE, headers={"Host": "mapilog.xyz"}).status_code == 400


def test_failed_login_and_logout_reject_cross_origin_and_replay(beta):
    _, client, _, private_text, reads = beta
    login = client.get(LOGIN)
    fields = form_fields(login, "/member/auth/preview")
    assert BeautifulSoup(login.content, "html.parser").find("a", href=RETURN) is not None
    assert client.post("/member/auth/preview", data=fields).status_code == 403
    flow = client.cookies[preview.LOGIN_COOKIE]
    bad_login = client.post(
        "/member/auth/preview", data={**fields, "csrf": "invalid"}, headers=ORIGIN,
    )
    assert bad_login.headers["location"] == RETURN
    assert preview.SESSION_COOKIE not in client.cookies
    guest = client.get(PRIVATE)
    assert "다시 시도해 주세요" in guest.text
    assert private_text not in guest.text
    assert reads == []

    client.cookies.set(preview.LOGIN_COOKIE, flow, path="/member/auth/preview")
    assert client.post("/member/auth/preview", data=fields, headers=ORIGIN).status_code == 303
    assert preview.SESSION_COOKIE not in client.cookies
    client.cookies.delete(preview.LOGIN_COOKIE, path="/member/auth/preview")
    sign_in(client)
    token = client.cookies[preview.SESSION_COOKIE]
    fields = form_fields(client.get(PRIVATE), "/member/logout")
    cross_origin = {"Origin": "https://example.invalid"}
    assert client.post("/member/logout", data=fields, headers=cross_origin).status_code == 403
    wrong_csrf = {**fields, "csrf": "wrong"}
    assert client.post("/member/logout", data=wrong_csrf, headers=ORIGIN).status_code == 403
    logged_out = client.post("/member/logout", data=fields, headers=ORIGIN)
    assert logged_out.headers["location"] == RETURN
    assert_private(logged_out)
    assert preview.SESSION_COOKIE not in client.cookies
    client.cookies.set(preview.SESSION_COOKIE, token)
    assert client.get(PRIVATE).status_code == 401
    client.cookies.delete(preview.SESSION_COOKIE)
    sign_in(client)
    assert "data-member-sign-up" not in client.get(PRIVATE).text


def test_stale_settings_keep_the_public_race_without_replaying_withdrawal(beta):
    _, client, _, private_text, reads = beta
    login = client.get(LOGIN)
    assert "부산 8경주" in login.text
    assert private_text not in login.text
    sign_in(client)
    settings = client.get(f"/member/account?slug={SLUG}")
    logout = form_fields(settings, "/member/logout")
    withdraw = form_fields(settings, "/member/withdraw")
    assert client.post("/member/logout", data=logout, headers=ORIGIN).status_code == 303
    for slug, href in ((SLUG, RETURN), ("https://example.invalid/", "/articles")):
        stale = client.post(
            "/member/withdraw", data={**withdraw, "confirm": "yes", "slug": slug}, headers=ORIGIN,
        )
        assert stale.status_code == 403
        assert_private(stale)
        page = BeautifulSoup(stale.content, "html.parser")
        assert page.find("a", href=href) and page.find(role="alert")
        assert not page.select('form[action="/member/withdraw"], input[name="csrf"]')
        assert private_text not in stale.text and "example.invalid" not in stale.text
    assert not reads


def test_withdrawal_revokes_other_sessions_and_preserves_public_article(beta):
    app, client, _, private_text, _ = beta
    sign_in(client)
    with TestClient(app, base_url=preview.ORIGIN, follow_redirects=False) as other:
        sign_in(other)
        assert private_text in other.get(PRIVATE).text
        settings = client.get(f"/member/account?slug={SLUG}")
        fields = form_fields(settings, "/member/withdraw")
        assert client.post("/member/withdraw", data=fields, headers=ORIGIN).status_code == 400
        result = client.post("/member/withdraw", data={**fields, "confirm": "yes"}, headers=ORIGIN)
        assert result.headers["location"] == RETURN
        assert_private(result)
        assert client.get(PRIVATE).status_code == 401
        assert other.get(PRIVATE).status_code == 401
        assert client.get(PUBLIC).status_code == 200


def test_withdrawn_racing_entry_and_unpublished_state_hide_member_manuscript(beta):
    _, client, directory, private_text, reads = beta
    sign_in(client)
    state_path = directory / "race_state.json"
    state = json.loads(state_path.read_text())
    state["roster"].pop()
    state_path.write_text(json.dumps(state))
    mismatch = client.get(PRIVATE)
    assert "상세 해설 준비 중" in mismatch.text
    assert private_text not in mismatch.text
    assert len(reads) == 1

    state["ready"] = False
    state_path.write_text(json.dumps(state))
    pending = client.get(PRIVATE)
    assert "상세 해설 준비 중" in pending.text
    assert private_text not in pending.text
    assert len(reads) == 1
    assert_private(pending)


def test_teaser_and_member_view_display_analysis_copy(beta):
    _, client, _, private_text, _ = beta
    guest = client.get(PRIVATE)
    assert guest.status_code == 401
    assert "8번이 바깥으로 나올 때 추격이 빨라지는 조건" in guest.text
    assert private_text not in guest.text

    sign_in(client)
    page = BeautifulSoup(client.get(PRIVATE).content, "html.parser")
    headings = [heading.get_text() for heading in page.select(".beta-member-content h3")]
    assert headings == [
        "마필로그의 판단", "구간별로 볼 장면", "기록과 전개 모의 비교", "판단이 달라지는 조건",
    ]
    assert "승식별 조합" not in page.get_text()


@pytest.mark.parametrize("structured", [True, False])
def test_betting_copy_in_an_existing_file_never_reaches_member_html(beta, structured):
    _, client, directory, private_text, reads = beta
    path = directory / "member.json"
    member = json.loads(path.read_text())
    forbidden = "복승 2번→6번 검증 문구"
    if structured:
        member["sections"]["combinations"] = [
            {"bet_type": "quinella", "horses": [2, 6], "condition": forbidden},
        ]
    else:
        member["sections"]["variables"] = forbidden
    path.write_text(json.dumps(member))

    assert forbidden not in client.get(PUBLIC).text
    assert forbidden not in client.get(PRIVATE).text
    assert not reads
    sign_in(client)
    response = client.get(PRIVATE)
    assert response.status_code == 200
    assert_private(response)
    assert len(reads) == 1
    assert 'data-member-state="pending"' in response.text
    assert forbidden not in response.text and private_text not in response.text

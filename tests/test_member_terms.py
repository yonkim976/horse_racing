from secrets import token_urlsafe

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from horse_racing.web.app import _is_mobile_request, create_app
from horse_racing.web.member_access import session_hash
from horse_racing.web.member_google import GoogleOIDC
from horse_racing.web.member_policy import TERMS_VERSION
from horse_racing.web.member_runtime import SITE, build_access
from horse_racing.web.member_store import MemberStore, create_test_schema


def test_member_terms_are_public_when_signup_is_closed(monkeypatch) -> None:
    monkeypatch.setenv("MAPILOG_MEMBER_ENABLED", "0")
    with TestClient(create_app(), base_url=SITE) as client:
        for layout in ("desktop", "mobile"):
            response = client.get("/terms", params={"layout": layout})
            assert response.status_code == 200
            assert response.headers["cache-control"] == "private, no-store"
            page = BeautifulSoup(response.content, "html.parser")
            assert page.html["data-layout"] == layout
            assert page.h1.get_text(strip=True) == "회원 이용약관"
            assert page.select_one('.info-content a[href="/privacy#member-policy"]')
            assert not page.select('a[href^="/member/"]')
            assert "현재 회원가입을 준비 중입니다" in page.select_one(".info-intro").get_text()
            assert TERMS_VERSION in page.select_one(".info-intro").get_text()
            assert [link["href"] for link in page.select("footer nav a")] == [
                "/guide", "/terms", "/privacy",
            ]
            assert [link["href"] for link in page.select(".info-index a")] == [
                f"#{section['id']}" for section in page.select(".info-section")
            ]
            for link in page.select('.public-info a[href^="#"]'):
                assert page.find(id=link["href"][1:]) is not None
            assert "만 19세 생일부터" in page.select_one("#join").get_text()
            assert "Google 인증만으로 로그인" in page.select_one("#join").get_text()
            assert "이의제기" in page.select_one("#restriction").get_text()
            assert "재가입" in page.select_one("#account").get_text()

        for path in ("/guide", "/privacy"):
            page = BeautifulSoup(client.get(path).content, "html.parser")
            assert page.select_one('footer a[href="/terms"]')
        assert client.get("/member/login").status_code == 404


def test_member_terms_and_account_link_are_available_when_signup_is_open(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'members.sqlite3'}")
    try:
        create_test_schema(engine)
        store = MemberStore(engine)
        access = build_access(
            store=store, edition=None, origin=SITE, secret=b"test-only-sign-in-key" * 2,
            mobile_view=_is_mobile_request,
            google=GoogleOIDC(
                "test.apps.googleusercontent.com", "test-secret", SITE + "/member/auth/callback",
            ),
        )
        with TestClient(create_app(member_beta=access), base_url=SITE) as client:
            result = client.get("/terms")
            assert result.status_code == 200
            terms = BeautifulSoup(result.content, "html.parser")
            assert terms.select_one('#account a[href="/member/account"]')
            assert "현재 회원가입을 준비 중입니다" not in terms.select_one(".info-intro").get_text()

            token = token_urlsafe(32)
            assert store.sign_in(
                subject_hash="a" * 64, session_hash=session_hash(token), previous_hash="",
            )
            client.cookies.set(access.session_cookie, token)
            result = client.get("/member/account")
            assert result.status_code == 200
            account = BeautifulSoup(result.content, "html.parser")
            assert account.select_one('.beta-privacy-info a[href="/terms"]')
            assert account.select_one('.beta-privacy-info a[href="/privacy#member-policy"]')
    finally:
        engine.dispose()

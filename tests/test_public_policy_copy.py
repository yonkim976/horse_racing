import re
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from horse_racing.web.app import create_app

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "src" / "horse_racing" / "web" / "templates"


def test_privacy_copy_covers_purpose_data_retention_choices_and_requests() -> None:
    with TestClient(create_app()) as client:
        page = BeautifulSoup(client.get("/privacy").text, "html.parser")
    policy = page.select_one(".public-info").get_text(" ", strip=True)
    for expected in (
        "개인정보 보호책임자",
        "수집 항목과 이용 목적",
        "IP 주소, 요청 URL",
        "일반 접속 기록은 30일",
        "필수 감사 기록은 400일",
        "마지막 활동 후 약 2분",
        "실제 정리 시점은 이용 상황에 따라 달라질 수 있습니다",
        "수신일부터 7일간 보관",
        "처리 완료 후 7일 이내 파기",
        "개인정보 열람·정정·삭제·처리정지 요청",
        "쿠키를 차단하거나 삭제",
        "방문 통계 거부",
        "‘필수만 허용’을",
        "‘전체 동의’는 방문 통계 수집·이용과 국외 이전을 모두 허용합니다",
        "한 항목만 선택해 저장하면 방문 통계는 수집하지 않습니다",
    ):
        assert expected in policy

    providers = page.select_one("#providers").get_text(" ", strip=True)
    for expected in (
        "일본 도쿄의 Cloud Run",
        "Cloud Logging",
        "글로벌 위치 설정",
        "Supabase Auth",
        "대한민국 서울",
        "Supabase Pte. Ltd.",
        "Google Analytics 4",
        "Google Cloud Korea LLC",
        "Google Asia Pacific Pte. Ltd.",
        "Amazon Web Services, Inc.",
        "제28조의8 제1항 제1호",
        "이벤트는 2개월, 사용자 데이터는 14개월",
        "사용자 식별자의 기간이 갱신",
        "개별 접속의 최종 처리 국가는 확인되지 않습니다",
        "Gmail",
        "국외 이전",
    ):
        assert expected in providers
    assert "매시간" in page.select_one("#retention").get_text()
    assert "_Required" not in policy and "_Default" not in policy


def test_public_policy_copy_does_not_show_internal_draft_or_unavailable_features() -> None:
    with TestClient(create_app()) as client:
        policy = client.get("/privacy").text
    footer = (TEMPLATES / "_site_footer.html").read_text(encoding="utf-8")

    assert '<time datetime="2026-12-16">2026년 12월 16일</time>' in policy
    assert "Cloudflare 프록시를 경유하는 경우" in policy
    assert "‘필수만 허용’을 선택해도 이 처리는 중단되지 않습니다" in policy
    assert "게시 전 검토본" not in policy
    assert "실제 게시일이나 운영 반영일이 아닙니다" not in policy
    assert "자동 삭제 기능은 구현되어 있지 않습니다" not in policy
    assert "Google Forms" not in policy
    assert "href=\"/feedback\"" not in footer
    assert 'href="/guide"' in footer
    assert 'href="/privacy"' in footer
    assert "한국마사회 공개 자료" in footer
    assert "경주 결과를 보장하지 않습니다" in footer


def test_mobile_prediction_copy_keeps_probability_and_history_meanings_clear() -> None:
    guide = (TEMPLATES / "mobile" / "_prediction_guide.html").read_text(
        encoding="utf-8"
    )

    assert "3위 안 입상 확률" in guide
    assert "약 300%" in guide
    assert "우승 확률이나 정확히 2·3위에 들 확률은 아닙니다" in guide
    assert "예측값 없음" in guide
    assert "계산된 확률이 0%" in guide
    assert "후착후보" in guide
    assert "실제 과거 경주의 착순" in guide
    assert "과거 결과가 미래 결과를 확정하지는 않습니다" in guide


def test_field_copy_and_checklist_cover_demo_revisit_and_qr_gate() -> None:
    field_notes = (
        ROOT / "docs" / "MAPILOG_BETA_PUBLIC_COPY_2026-10-03.txt"
    ).read_text(encoding="utf-8")

    for expected in (
        "[20초 소개]",
        "[3분 시연 순서]",
        "[현장 질문 하나]",
        "[다음 주 재방문 문구]",
        "[QR 안내판 문구]",
        "https://mapilog.xyz/ 는 404 상태",
        "QR을 만들거나 인쇄하지 않습니다",
        "[Google Form 도입 시에만 사용할 안내 초안]",
        "Gmail 받은편지함과 보낸편지함에서 삭제한 뒤 휴지통도 비웁니다",
        "국외 처리 조건은 현재 확인되지 않았습니다",
    ):
        assert expected in field_notes


def test_final_public_pages_render_without_database_access(monkeypatch) -> None:
    monkeypatch.delenv("MAPILOG_OPERATOR_NAME", raising=False)
    monkeypatch.delenv("MAPILOG_CONTACT_EMAIL", raising=False)

    def no_database_access():
        raise AssertionError("guide and privacy pages must not open a database session")

    with TestClient(create_app(session_factory=no_database_access)) as client:
        guide = client.get("/guide")
        mobile_guide = client.get(
            "/guide",
            headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"},
        )
        privacy = client.get("/privacy")
        mobile_privacy = client.get("/privacy?layout=mobile")

    for response, count in ((guide, 5), (mobile_guide, 5), (privacy, 6), (mobile_privacy, 6)):
        assert response.status_code == 200
        page = BeautifulSoup(response.text, "html.parser")
        assert page.select_one("body.mapilog-page .mag-header")
        assert page.select_one("main#mag-main .public-info")
        assert not re.search(
            r"BETA|베타|시험 운영|시범 운영|디자인 시안|검토용|초안", page.get_text()
        )
        footer = page.select_one("footer.site-footer")
        assert [link["href"] for link in footer.select("nav a")] == ["/guide", "/privacy"]
        for control in ("feedback", "stats"):
            opener = footer.select_one(f"button[data-{control}-open]")
            assert page.find("dialog", id=opener["aria-controls"])
        assert not page.select('script[src*="googletagmanager.com"]')
        links = [a["href"] for a in page.select(".info-index a")]
        sections = page.select(".info-section")
        assert len(sections) == count
        assert links == ["#" + section["id"] for section in sections]
        for section in sections:
            assert section["aria-labelledby"] == section.h2["id"]

    assert 'data-layout="mobile"' in mobile_privacy.text
    assert 'content="noindex,follow"' in mobile_privacy.text
    assert "우승 확률" in guide.text and "입상 확률" in guide.text
    assert 'href="/racing-guide"' in guide.text and 'href="/#mapilog-tv"' in guide.text
    assert "3위 안에 들 확률" in guide.text
    assert "‘거리별 분석’" in guide.text and "‘합류부’ 버튼" not in guide.text
    assert "개인정보처리방침" in privacy.text
    assert privacy.text.count('href="mailto:mapilog999@gmail.com">mapilog999@gmail.com</a>') == 2
    assert "게시 전 검토본" not in privacy.text


def test_analytics_needs_two_opt_ins_on_public_pages() -> None:
    with TestClient(create_app(), base_url="https://mapilog.xyz") as client:
        for path in ("/guide", "/privacy", "/guide?layout=mobile", "/privacy?layout=mobile"):
            html = client.get(path).text
            page = BeautifulSoup(html, "html.parser")
            assert "googletagmanager.com/" not in html
            assert len(page.select('script[defer][data-container][data-measurement]')) == 1
            assert not page.select("script[data-suppress-notice]")
            actions = page.select(".stats-notice button")
            assert [b.get_text(strip=True) for b in actions] == [
                "필수만 허용", "설정하기", "전체 동의"
            ]
            assert page.select_one(".stats-notice [data-stats-allow]")
            assert page.select_one(".stats-notice [data-stats-deny]")
            assert page.select_one("#stats-dialog .stats-required")
            assert page.select_one("footer [data-stats-open]")
            boxes = page.select('#stats-dialog input[type="checkbox"]')
            assert [b["name"] for b in boxes] == ["analytics-collection", "analytics-transfer"]
            assert not any(b.has_attr("checked") for b in boxes)
            if path.startswith("/privacy"):
                assert page.select_one("#choices [data-stats-open]")
                for link in page.select(".public-info a[href^='#']"):
                    assert page.find(id=link["href"][1:]) is not None

    with TestClient(create_app()) as client:
        assert "data-container=" not in client.get("/privacy").text


def test_web_fonts_are_served_locally_with_licenses_and_versioned_caching() -> None:
    with TestClient(create_app()) as client:
        for layout in ("desktop", "mobile"):
            response = client.get("/privacy", params={"layout": layout})
            policy = response.headers["content-security-policy"]
            assert "font-src 'self';" in policy
            assert "style-src 'self' 'unsafe-inline';" in policy
            for host in ("fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net"):
                assert host not in response.text and host not in policy
            page = BeautifulSoup(response.text, "html.parser")
            assert "글꼴은 마필로그에서 제공합니다" in page.get_text()
            sheets = page.select('link[rel="stylesheet"][href*="/static/fonts/"]')
            assert len(sheets) == 2
            for sheet in sheets:
                url = sheet["href"]
                assert url.startswith("http://testserver/static/fonts/")
                css = client.get(url)
                assert css.status_code == 200
                assert "immutable" in css.headers["cache-control"]
                files = re.findall(r"url\(\./([\w./-]+\.woff2)\)", css.text)
                assert files and len(files) == css.text.count("@font-face")
                directory = url.rsplit("/", 1)[0]
                license_text = client.get(directory + "/LICENSE.txt").text
                assert "SIL OPEN FONT LICENSE" in license_text.upper()
                folder = TEMPLATES.parent / urlsplit(directory).path.lstrip("/")
                for filename in files:
                    assert (folder / filename).read_bytes().startswith(b"wOF2")
                font = client.get(directory + "/" + files[-1])
                assert font.status_code == 200
                assert font.headers["content-type"] == "font/woff2"
                assert "immutable" in font.headers["cache-control"]

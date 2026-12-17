import json

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from scripts import member_beta_preview as preview

ROUNDS = (8, 9, 10)
START_TIMES = {8: "16:40", 9: "17:10", 10: "17:40"}
PICK_NUMBERS = (3, 4, 5, 8, 9)


def public_url(number):
    return f"/articles/2026-12-18-busan-{number}r"


def judgment(number):
    return f"{number}경주 비공개 검증 문구"


def source(number):
    return f"internal-test-source/{number}.csv"


@pytest.fixture
def edition(request, tmp_path, monkeypatch):
    complete = getattr(request, "param", True)
    for number in reversed(ROUNDS):
        # File discovery order deliberately disagrees with the race schedule.
        directory = tmp_path / f"{10 - number:02d}"
        directory.mkdir()
        for filename in ("public.json", "member.json", "race_state.json"):
            if filename == "public.json" and number == 9 and not complete:
                continue
            document = json.loads((preview.EXAMPLE_DIR / filename).read_text())
            document.update(slug=public_url(number).rsplit("/", 1)[1], revision=f"test-{number}")
            if filename == "public.json":
                document["race"]["start_time"] = START_TIMES[number]
                document.update(
                    question=f"{number}경주 공개 검증 문구",
                    recommendations=[
                        {"number": pick, "name": f"테스트마{pick}"} for pick in PICK_NUMBERS
                    ],
                    pace=None,
                    key_point="공개 승부처 검증 문구",
                    failure_condition="공개 조건 검증 문구",
                    member_teaser="공개 미리보기 검증 문구",
                )
            if filename == "member.json":
                document["sections"] = {"judgment": judgment(number)}
                document["metrics"] = [
                    {**document["metrics"][0], "label": "테스트 수치", "source": source(number)}
                ]
            (directory / filename).write_text(json.dumps(document))

    private_reads = []
    read_json = preview.read_json

    def track_read(path):
        if path.name == "member.json":
            private_reads.append(path)
        return read_json(path)

    monkeypatch.setattr(preview, "read_json", track_read)
    with preview.preview_app(tmp_path) as app:
        with TestClient(app, base_url=preview.ORIGIN, follow_redirects=False) as client:
            yield client, private_reads


def get_page(client, path, **kwargs):
    response = client.get(path, **kwargs)
    assert response.status_code == 200
    return response, BeautifulSoup(response.content, "html.parser")


def next_link(page):
    return page.select_one('a[data-beta-event="mapilog_next_race_click"]')


def test_one_session_reads_three_races_in_order(edition):
    client, private_reads = edition
    current = public_url(8)
    first_slug = current.rsplit("/", 1)[1]
    _, login_page = get_page(client, f"/member/login?slug={first_slug}")
    form = login_page.select_one('form[action="/member/auth/preview"]')
    assert form is not None
    fields = {field["name"]: field["value"] for field in form.select('input[type="hidden"]')}
    response = client.post(
        "/member/auth/preview",
        data=fields,
        headers={"Origin": preview.ORIGIN},
    )
    assert response.status_code == 303
    assert response.headers["location"] == current + "#member-analysis"
    token = client.cookies[preview.SESSION_COOKIE]

    for number in ROUNDS:
        assert current == public_url(number)
        response, article = get_page(client, current)
        assert judgment(number) not in response.text
        fallback = article.select_one("[data-member-fallback] a")
        assert fallback is not None
        member, panel = get_page(client, fallback["href"])
        assert panel.select_one('[data-member-state="member"]') is not None
        assert judgment(number) in member.text
        assert source(number) not in member.text
        assert member.headers["cache-control"] == "private, no-store"
        assert client.cookies[preview.SESSION_COOKIE] == token
        link = next_link(article)
        if number == ROUNDS[-1]:
            assert link is None
        else:
            assert link is not None
            current = link["href"]

    assert len(private_reads) == len(ROUNDS)


@pytest.mark.parametrize("edition", [False], indirect=True, ids=["missing-public-race"])
def test_next_race_skips_an_entry_with_only_member_content(edition):
    client, private_reads = edition
    _, page = get_page(client, public_url(8))
    link = next_link(page)
    assert link is not None
    assert link["href"] == public_url(10)
    assert client.get(public_url(9)).status_code == 404
    assert client.get("/member" + public_url(9)).status_code == 404
    assert private_reads == []


@pytest.mark.parametrize("headers", [{}, {"user-agent": "Mozilla/5.0 iPhone"}])
def test_public_views_show_number_order_without_member_content(edition, headers):
    client, private_reads = edition
    paths = ("/", "/articles", *(public_url(number) for number in ROUNDS))
    for path in paths:
        response, page = get_page(client, path, headers=headers)
        for number in ROUNDS:
            assert judgment(number) not in response.text
            assert source(number) not in response.text
        if path == "/":
            cards = page.select("a.home-story")
            assert [card["href"] for card in cards] == [public_url(number) for number in ROUNDS]
            picks = [card.select_one(".home-story-picks") for card in cards]
            assert all(pick.get("aria-label") == "추천 5두 · 마번순" for pick in picks)
        elif path == "/articles":
            cards = page.select("a.race-articles-card")
            assert [card["href"] for card in cards] == [public_url(number) for number in ROUNDS]
            picks = [card.select_one(".race-articles-recommendations") for card in cards]
            assert all("마번순" in pick.get_text() for pick in picks)
        else:
            picks = page.select(".beta-picks")
            assert len(picks) == 1
            assert "마번순" in picks[0].get_text()
        for pick in picks:
            assert [badge.get_text(strip=True) for badge in pick.select(".silk-number")] == [
                str(number) for number in PICK_NUMBERS
            ]
            assert [item.get_text(" ", strip=True) for item in pick.select("li")] == [
                f"{number} 테스트마{number}" for number in PICK_NUMBERS
            ]
    assert private_reads == []


@pytest.mark.usefixtures("edition")
def test_default_app_leaves_member_routes_disabled():
    from sqlalchemy.orm import sessionmaker

    from horse_racing.web.app import create_app

    with TestClient(create_app(sessionmaker()), follow_redirects=False) as client:
        for path in ("/member" + public_url(8), "/member/login", "/member/account"):
            assert client.get(path).status_code == 404
        for path in ("/member/auth/preview", "/member/logout", "/member/withdraw"):
            # The generic public GET route can match the path but cannot accept POST.
            assert client.post(path).status_code in {404, 405}

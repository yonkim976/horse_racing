import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from horse_racing.article_publishing import load_article_files, publish_articles
from horse_racing.db.base import Base
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import (
    Horse,
    HorseTraining,
    Jockey,
    JockeyChange,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.web.app import create_app
from horse_racing.web.database import create_web_session_factory
from horse_racing.web.race_articles import article_prose_parts, article_record_points

_THIRD_PARTY_DATA = re.compile(
    r"검\s*빛|gumvit|인기도|(?<![가-힣])인기|전문지|전문위원|[0-9]+\s*점\b",
    re.I,
)


_SEED_DIR = Path("src/horse_racing/web/data/race_articles")


@pytest.fixture
def article_database(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'articles.sqlite3'}"
    engine = create_engine_for_url(database_url)
    Base.metadata.create_all(engine)
    writer = sessionmaker(bind=engine)
    reader = create_web_session_factory(database_url)
    return writer, reader


@pytest.fixture
def archive_client(article_database):
    writer, reader = article_database
    articles = load_article_files(sorted(_SEED_DIR.glob("*.json")))
    with writer.begin() as session:
        publish_articles(session, articles)
        publish_articles(session, articles)
    with reader() as session:
        stored = dict(session.execute(select(RaceArticle.slug, RaceArticle.content)).all())
        assert stored == articles
    with TestClient(create_app(session_factory=reader)) as client:
        yield client


def test_public_race_article_uses_database_content(archive_client):
    detail_path = "/articles/2026-11-27-busan-1r"
    client = archive_client
    for user_agent, layout in [("Mozilla/5.0", "desktop"), ("Mozilla/5.0 iPhone", "mobile")]:
        headers = {"user-agent": user_agent}
        listing = client.get("/articles", headers=headers)
        assert listing.status_code == 200
        assert "user-agent" in listing.headers["vary"].lower()
        index = BeautifulSoup(listing.text, "html.parser")
        assert index.html["data-layout"] == layout
        assert index.select_one('nav a[href="/articles"][aria-current="page"]')
        card = index.select_one(f'main a.race-articles-card[href="{detail_path}"]')
        assert card.select_one(".race-articles-card-round").get_text(strip=True) == "1R"
        assert card.select_one(".race-articles-card-title").get_text(strip=True) == (
            "하이캔디의 첫발과 해담이의 첫 코너 자리"
        )
        picks = card.select(".race-articles-picks li")
        assert [pick.get_text(" ", strip=True) for pick in picks] == [
            "7 하이캔디", "8 해담이", "5 스피드엔젤", "3 오션제니스",
        ]
        assert "글 보러가기" in card.select_one(".race-articles-card-cta").get_text()

        response = client.get(detail_path, headers=headers)
        assert response.status_code == 200
        assert not _THIRD_PARTY_DATA.search(response.text)
        detail = BeautifulSoup(response.text, "html.parser")
        assert detail.html["data-layout"] == layout
        assert detail.h1.get_text(strip=True) == card.select_one(
            ".race-articles-card-title"
        ).get_text(strip=True)
        assert detail.select_one('link[rel="canonical"]')["href"] == (
            "https://mapilog.xyz" + detail_path
        )
        assert len(detail.select("#summary li")) == 3
        assert len(detail.select("#pace dt")) == 3
        assert len(detail.select("#variables li")) == 3
        assert [node["id"] for node in detail.select(".race-article-runners details")] == [
            f"horse-{number}" for number in range(1, 12)
        ]
        assert len(detail.select(".race-article-runners details:not([open])")) == 11
        horse_links = detail.select("#picks [data-article-horse-link]")
        assert len(horse_links) == 4
        assert "silk-7" in horse_links[0].select_one(".silk-number")["class"]
        assert detail.select_one("#horse-11 summary .silk-11")
        assert detail.select_one(".race-article-model .silk-number")
        assert all(
            detail.select_one(link["href"] + " .race-article-facts") for link in horse_links
        )
    assert client.get("/articles/draft").status_code == 404
    assert "<loc>https://mapilog.xyz/articles</loc>" in client.get("/sitemap.xml").text
    sitemap = client.get("/sitemaps/articles.xml")
    assert f"<loc>https://mapilog.xyz{detail_path}</loc>" in sitemap.text


def test_article_archive_contains_every_race_and_excludes_third_party_data(archive_client):
    cities_by_day = {
        "2026-11-29": {"seoul": range(1, 12), "yeongcheon": range(1, 7)},
        "2026-11-28": {"seoul": range(1, 12), "jeju": range(1, 7)},
        "2026-11-27": {"busan": range(1, 11), "jeju": range(1, 8)},
        "2026-11-22": {"seoul": (1, 9, 10, 11), "yeongcheon": (5, 6)},
    }
    review = "/articles/2026-11-28-seoul-7-11r-review"
    expected = {review} | {
        f"/articles/{day}-{city}-{number}r"
        for day, cities in cities_by_day.items()
        for city, races in cities.items()
        for number in races
    }

    client = archive_client
    listing = client.get("/articles")
    assert listing.status_code == 200
    assert not _THIRD_PARTY_DATA.search(listing.text)
    index = BeautifulSoup(listing.text, "html.parser")
    archive = [link["href"] for link in index.select(".race-articles-card")]
    assert len(archive) == len(set(archive))
    assert expected <= set(archive)
    dates = [section["id"] for section in index.select(".race-articles-day")]
    assert dates == sorted(dates, reverse=True)
    friday_venues = index.select("#day-2026-11-27 .race-articles-venue")
    friday_rounds = {
        venue.h3.get_text(strip=True): [
            heading.get_text(strip=True) for heading in venue.select(".race-articles-card-round")
        ]
        for venue in friday_venues
    }
    assert friday_rounds == {
        "부산": [f"{n}R" for n in range(1, 11)],
        "제주": [f"{n}R" for n in range(1, 8)],
    }
    review_card = index.select_one(f'a.race-articles-card[href="{review}"]')
    assert review_card.select_one(".race-articles-card-round").get_text(strip=True) == "7~11R 복기"
    assert review_card.select_one(".race-articles-card-title").get_text(strip=True) == (
        "첫 코너의 자리와 직선의 역전"
    )
    assert review_card.find_parent("section").h3.get_text(strip=True) == "서울"
    assert review_card.select_one(".race-articles-picks") is None
    assert "글 보러가기" in review_card.select_one(".race-articles-card-cta").get_text()

    sitemap = client.get("/sitemaps/articles.xml")
    sitemap_root = ElementTree.fromstring(sitemap.content)
    sitemap_urls = {element.text for element in sitemap_root.findall(".//{*}loc")}
    assert {f"https://mapilog.xyz{path}" for path in archive} <= sitemap_urls

    for path in archive:
        response = client.get(path)
        assert response.status_code == 200, path
        assert not _THIRD_PARTY_DATA.search(response.text), path
        detail = BeautifulSoup(response.text, "html.parser")
        assert detail.select_one("#summary li"), path
        if path == review:
            assert len(detail.select("section[id^=review-]")) == 5
        picks = detail.select("#picks [data-article-horse-link]")
        assert all(detail.select_one(link["href"] + " summary") for link in picks), path


def test_article_weekend_tabs_include_unpublished_days_and_keep_archive_links(
    archive_client, monkeypatch,
):
    monkeypatch.setattr("horse_racing.web.app.today_seoul", lambda: date(2026, 12, 2))
    response = archive_client.get("/articles")
    assert response.status_code == 200
    page = BeautifulSoup(response.content, "html.parser")
    tabs = page.select_one("[data-article-date-tabs]")
    assert tabs["data-default-day"] == "2026-12-04"
    assert [(link.strong.text, link["href"]) for link in tabs.select("a")] == [
        ("금요일", "#day-2026-12-04"),
        ("토요일", "#day-2026-12-05"),
        ("일요일", "#day-2026-12-06"),
    ]
    assert [
        [(badge.text, badge["data-racecourse"]) for badge in link.select("abbr")]
        for link in tabs.select("a")
    ] == [
        [("부", "부산"), ("제", "제주")],
        [("서", "서울"), ("제", "제주")],
        [("서", "서울"), ("영", "영천")],
    ]
    assert len(page.select(".race-articles-empty-day")) == 3
    assert json.loads(page.select_one("#article-archive-dates").string) == [
        "2026-11-22", "2026-11-27", "2026-11-28", "2026-11-29",
    ]
    assert page.select_one("#day-2026-11-27 .race-articles-card")


def test_article_publication_metadata_on_desktop_mobile_and_sitemap(article_database):
    writer, reader = article_database
    slug = "2026-11-29-seoul-1r"
    articles = load_article_files([_SEED_DIR / f"{slug}.json"])
    headline = '캔들스스타 </script><script>alert("title")</script>'
    articles[slug]["title"] = headline
    with writer.begin() as session:
        publish_articles(session, articles)
        row = session.get(RaceArticle, slug)
        row.published_at = datetime(2026, 12, 1, 19, 27, tzinfo=UTC)
        row.updated_at = datetime(2026, 12, 2, 20, 37, tzinfo=UTC)

    path = f"/articles/{slug}"
    canonical = f"https://mapilog.xyz{path}"
    published = "2026-12-02T04:27:00+09:00"
    modified = "2026-12-03T05:37:00+09:00"
    with TestClient(create_app(session_factory=reader)) as client:
        for layout in ("desktop", "mobile"):
            response = client.get(f"{path}?layout={layout}")
            assert response.status_code == 200
            detail = BeautifulSoup(response.content, "html.parser")
            assert detail.html["data-layout"] == layout
            assert detail.title.get_text(strip=True).startswith("2026.11.29 서울 1R 경마 분석 |")
            assert detail.h1.get_text(strip=True) == headline
            assert '<script>alert("title")</script>' not in response.text
            byline = detail.select_one(".race-article-byline")
            assert byline.get_text(" ", strip=True) == (
                "작성 마필로그 발행 2026.12.02 04:27 수정 2026.12.03 05:37"
            )
            assert [tag["datetime"] for tag in byline.select("time")] == [published, modified]
            script = detail.select_one('script[type="application/ld+json"]')
            graph = json.loads(script.string)["@graph"]
            article = next(node for node in graph if node["@type"] == "Article")
            assert article["mainEntityOfPage"]["@id"] == canonical + "#webpage"
            assert article["headline"] == headline
            assert article["author"]["name"] == "마필로그"
            publisher = next(node for node in graph if node["@type"] == "Organization")
            assert article["publisher"]["@id"] == publisher["@id"]
            trail = next(node for node in graph if node["@type"] == "BreadcrumbList")
            assert trail["itemListElement"][-1]["item"] == canonical
            for field, value in (("published", published), ("modified", modified)):
                tag = detail.select_one(f'meta[property="article:{field}_time"]')
                assert tag["content"] == value
            assert article["datePublished"] == published
            assert article["dateModified"] == modified

        sitemap = ElementTree.fromstring(client.get("/sitemaps/articles.xml").content)
        url = sitemap.find("{*}url")
        assert url.findtext("{*}loc") == canonical
        assert url.findtext("{*}lastmod") == modified


def test_article_preoff_status_follows_same_article_revision(article_database, monkeypatch):
    writer, reader = article_database
    slug = "2026-11-29-seoul-1r"
    article = load_article_files([_SEED_DIR / f"{slug}.json"])[slug]
    article["summary"].insert(0, {
        "lead": "사전 분석",
        "text": ("출발 25분 전인 10:10에 그때까지 확인된 주로·마체중·출전 변경을 "
                 "이 글에 반영할 예정입니다."),
    })
    now = monotonic()
    monkeypatch.setattr("horse_racing.web.security.monotonic", lambda: now)
    with writer.begin() as session:
        publish_articles(session, {slug: article})
    path = f"/articles/{slug}"
    with TestClient(create_app(session_factory=reader)) as client:
        preview = BeautifulSoup(client.get(path).content, "html.parser")
        status = preview.select_one(".race-article-byline + .race-article-update")
        assert status["data-stage"] == "planned"
        assert status.get_text(" ", strip=True) == "사전 분석 10:10 반영 예정"
        assert status.time["datetime"] == "2026-11-29T10:10:00+09:00"
        assert "반영할 예정" not in preview.select_one("#summary").get_text()

        message = "10:11 한국마사회 공개 자료 확인. 다습 주로, 함수율 11% · 마체중 10/10두 확인."
        article["summary"][0] = {"lead": "출발 전 업데이트", "text": message}
        article["variables"] = [
            {
                "lead": "기수·부담중량 변경",
                "text": "5 캔들스스타의 부담중량은 53kg으로 변경됐습니다.",
            },
        ]
        with writer.begin() as session:
            publish_articles(session, {slug: article}, replace=True)
        now += 21
        for layout in ("desktop", "mobile"):
            detail = BeautifulSoup(client.get(path + f"?layout={layout}").content, "html.parser")
            status = detail.select_one(".race-article-byline + .race-article-update")
            assert status["data-stage"] == "checked"
            assert status.get_text(" ", strip=True) == "출발 전 업데이트 10:11 확인"
            first = detail.select_one("#summary li").get_text(" ", strip=True)
            assert "부담중량은 53kg으로 변경됐습니다." in first
            assert message in first


def test_race_details_link_only_to_matching_published_article(article_database):
    writer, reader = article_database
    source_slug = "2026-11-29-seoul-1r"
    document = load_article_files([_SEED_DIR / f"{source_slug}.json"])[source_slug]
    slug = "seoul-one-analysis"
    race_day = date(2026, 11, 29)
    with writer.begin() as session:
        publish_articles(session, {slug: {**document, "slug": slug, "race": "서울 1경주"}})
        seoul = Racecourse(kra_meet_code=1, code="seoul", name_ko="서울")
        yeongcheon = Racecourse(kra_meet_code=4, code="yeongcheon", name_ko="영천")
        races = [
            Race(racecourse=course, race_date_local=day, race_number=number, distance_m=1400,
                 grade="국6등급", status="scheduled")
            for course, day, number in (
                (seoul, race_day, 1), (seoul, race_day, 2), (yeongcheon, race_day, 1),
                (seoul, race_day - timedelta(days=1), 1),
            )
        ]
        session.add_all(races)
        session.flush()
        matching_race, *other_races = [race.id for race in races]

    with TestClient(create_app(session_factory=reader)) as client:
        for layout in ("desktop", "mobile"):
            for race_id in (matching_race, *other_races):
                response = client.get(f"/races/{race_id}?layout={layout}")
                assert response.status_code == 200
                page = BeautifulSoup(response.content, "html.parser")
                assert page.html["data-layout"] == layout
                link = page.select_one(f'main a[href="/articles/{slug}"]')
                if race_id == matching_race:
                    assert link is not None, (layout, race_id)
                    assert link.get_text(strip=True) == (
                        "분석글" if layout == "desktop" else "이 경주 분석글 보기"
                    )
                else:
                    assert link is None


def test_publish_and_replace_without_restarting_the_web_app(article_database, monkeypatch):
    writer, reader = article_database
    now = monotonic()
    monkeypatch.setattr("horse_racing.web.security.monotonic", lambda: now)
    slug = "2026-11-27-busan-1r"
    articles = load_article_files([_SEED_DIR / f"{slug}.json"])
    path = f"/articles/{slug}"

    with TestClient(create_app(session_factory=reader)) as client:
        assert client.get(path).status_code == 404
        assert path not in client.get("/articles").text
        with writer.begin() as session:
            publish_articles(session, articles)
        now += 21
        assert path in client.get("/articles").text
        assert "하이캔디의 첫발과 해담이의 첫 코너 자리" in client.get(path).text
        assert path in client.get("/sitemaps/articles.xml").text

        revised = {slug: {
            **articles[slug],
            "title": "수정한 분석글 제목",
            "description": "수정한 분석글 설명",
            "picks": [{"label": "관심마", "horses": [
                {"number": number, "text": ""} for number in ("7", "8", "7", "5", "3", "1", "2")
            ]}],
        }}
        with pytest.raises(ValueError, match="--replace"), writer.begin() as session:
            publish_articles(session, revised)
        assert "하이캔디의 첫발과 해담이의 첫 코너 자리" in client.get(path).text

        with writer.begin() as session:
            publish_articles(session, revised, replace=True)
        now += 21
        assert revised[slug]["title"] in client.get(path).text
        archive = client.get("/articles").text
        assert revised[slug]["description"] not in archive
        index = BeautifulSoup(archive, "html.parser")
        card = index.select_one(f'a.race-articles-card[href="{path}"]')
        assert card.select_one(".race-articles-card-title").get_text(strip=True) == revised[slug][
            "title"
        ]
        assert [pick["class"] for pick in card.select(".silk-number")] == [
            ["silk-number", f"silk-{number}"] for number in (7, 8, 5, 3, 1)
        ]


def test_article_separates_total_training_and_jockey_sessions(article_database):
    writer, reader = article_database
    slug = "2026-11-29-seoul-1r"
    race_day = date(2026, 11, 29)
    with writer.begin() as session:
        publish_articles(session, load_article_files([_SEED_DIR / f"{slug}.json"]))
        race = Race(racecourse=Racecourse(kra_meet_code=1, code="seoul", name_ko="서울"),
                    race_date_local=race_day, race_number=1, distance_m=1400)
        ghost = Horse(kra_horse_id="ghost", name_ko="고스트불릿", origin_country="한국(포)",
                      birth_date=date(2024, 3, 1), sex="암말")
        candle = Horse(kra_horse_id="candle", name_ko="캔들스스타", origin_country="미국",
                       birth_date=date(2023, 1, 1), sex="거세마")
        rider = Jockey(kra_jockey_id="101", name_ko="루이스")
        other = Jockey(kra_jockey_id="102", name_ko="조재로")
        ghost_entry = RaceEntry(
            race=race, horse=ghost, jockey=rider, horse_number=9, carried_weight_kg=55,
        )
        prior = Race(racecourse=race.racecourse, race_date_local=race_day - timedelta(days=21),
                     race_number=1, distance_m=1200)
        skipped = Race(racecourse=race.racecourse, race_date_local=race_day - timedelta(days=7),
                       race_number=1, distance_m=1400)
        session.add_all([
            ghost_entry,
            RaceEntry(race=race, horse=candle, jockey=other, horse_number=5, carried_weight_kg=53),
            RaceResult(finish_position=5, race_entry=RaceEntry(
                race=prior, horse=ghost, jockey=rider, horse_number=1, carried_weight_kg=54.5,
            )),
            RaceResult(finish_position=3, race_entry=RaceEntry(
                race=prior, horse=candle, jockey=rider, horse_number=2, carried_weight_kg=53,
            )),
            RaceResult(finish_position=94, race_entry=RaceEntry(
                race=skipped, horse=ghost, jockey=other, horse_number=1, carried_weight_kg=56,
            )),
            JockeyChange(
                horse=ghost, meet_code=1, race_date_local=race_day,
                race_number=1, horse_number=9, observed_at_ms=1,
                jockey_before_id="102", jockey_before_name="조재로",
                jockey_after_id="101", jockey_after_name="루이스",
                carried_weight_before_kg=55.5, carried_weight_after_kg=55,
            ),
        ])
        for horse, days_before, role, rider_id in (
            (ghost, 28, "기수", "102"),
            (ghost, 1, "조교사", "101"),
            (ghost, 0, "기수", "101"),
            (ghost, 29, "기수", "101"),
            (candle, 1, "기수", "102"),
        ):
            session.add(HorseTraining(
                horse=horse, meet_code=1,
                training_date_local=race_day - timedelta(days=days_before),
                rider_type=role, rider_id=rider_id, observed_at_ms=1,
            ))

    with TestClient(create_app(session_factory=reader)) as client:
        url = f"/articles/{slug}?layout=mobile"
        card_url = f"/api/articles/{slug}/runners"
        detail = BeautifulSoup(client.get(url).content, "html.parser")
        before = client.get(card_url)
        assert before.headers["cache-control"] == "no-store"
        assert before.json()["9"]["race_day"] == ["기수 루이스", "부중 55kg"]
        assert before.json()["9"]["previous_changes"] == ["부중 54.5kg → 55kg"]
        assert before.json()["5"]["previous_changes"] == ["기수 루이스 → 조재로"]
        assert before.json()["9"]["notices"] == [
            "기수 변경 조재로 → 루이스", "부중 변경 55.5kg → 55kg",
        ]
        with writer.begin() as session:
            entry = session.scalar(select(RaceEntry).where(RaceEntry.horse_number == 9))
            entry.body_weight_kg = 472
            entry.body_weight_change_kg = -4
        fresh = client.get(card_url).json()
        assert fresh["9"]["race_day"][-1] == "마체중 472kg (-4)"
        assert fresh["5"]["race_day"] == ["기수 조재로", "부중 53kg"]
        assert "10" not in fresh
        mobile = BeautifulSoup(client.get(url).content, "html.parser")
    ghost_training = detail.select_one("#horse-9 .race-article-training").get_text(" ", strip=True)
    candle_training = detail.select_one("#horse-5 .race-article-training").get_text(" ", strip=True)
    assert ghost_training == "전체 조교 2회 루이스 기수 직접 조교 0회 확인"
    assert candle_training == "전체 조교 1회 조재로 기수 직접 조교 1회 확인"
    assert detail.select_one("#horse-10 .race-article-training") is None
    assert "기수 조교는 확인 0회" in detail.select_one("#horse-10 .race-article-facts").get_text()
    assert detail.select_one("#horse-9 summary small").get_text(strip=True) == "한 2 암"
    assert detail.select_one("#horse-9 summary strong + small")
    assert detail.select_one("#horse-5 summary small").get_text(strip=True) == "미 3 거"
    current = detail.select_one("#horse-9 summary [data-runner-name] ~ [data-runner-race-day]")
    assert current.get_text(strip=True) == "기수 루이스 · 부중 55kg"
    previous = detail.select_one("#horse-9 summary [data-runner-previous-changes]")
    assert previous.get_text(strip=True) == "직전 대비 · 부중 54.5kg → 55kg"
    notice = detail.select_one("#horse-9 summary [data-runner-notices]")
    assert notice.get_text(strip=True) == (
        "당일 공지 · 기수 변경 조재로 → 루이스 · 부중 변경 55.5kg → 55kg"
    )
    assert detail.select_one("#horse-10 [data-runner-previous-changes]")["hidden"] == ""
    assert "마체중 472kg (-4)" in mobile.select_one("#horse-9 summary").get_text(" ", strip=True)


def test_article_groups_legacy_records_by_event(archive_client):
    slug = "2026-11-29-seoul-1r"
    detail = BeautifulSoup(archive_client.get(f"/articles/{slug}").content, "html.parser")
    records = [point.get_text() for point in detail.select("#horse-2 .race-article-bullets > li")]
    assert [record.split(".", 1)[0] for record in records] == [
        "수말, 55kg, 푸르칸, 정하백",
        "9월 10일 건조 1000m 심사 8착, 유보, 진입불량, 푸르칸",
        "10월 17일 1000m 4번, 안드레, 55kg, 8착 1:05",
        "11월 5일 다습 1000m 심사는 10착, 연습, 안드레, 바로 앞과 6마신",
        "11월 6~7일 좌제3중수골 골막염",
        "11월 15일과 18일 양후지 근육통",
        "8착의 기수는 안드레다",
    ]
    assert "바로 앞과 머리 차이. S1F는" in records[2]
    assert "G1F는 5·8·3 다음." in records[2]
    ghost_records = detail.select("#horse-9 .race-article-bullets > li")
    assert len(ghost_records) == 4
    assert "S1F 13.9초를 찍고" in ghost_records[1].get_text()
    assert ghost_records[1].get_text().endswith("우승마와는 2.1초 차였습니다.")
    original = json.loads((_SEED_DIR / f"{slug}.json").read_text())["runners"]["2"]["record"]
    assert " ".join(records) == original


def test_article_keeps_author_supplied_record_paragraphs():
    first = "10월 17일 1000m에서 8착했습니다. 11월 1일과 비교하면 S1F가 빨랐습니다."
    second = "이번에는 초반 자리가 중요합니다. 안쪽에서 경주합니다."
    assert article_record_points(f"{first}\r\n \r\n{second}") == [first, second]


def test_article_prose_uses_silk_colors_for_horse_references(archive_client):
    text = (
        "1 세이브퀸, 4·9가 앞서고 5와 3이 따라갑니다. "
        "1400m, 55.5kg, 0.4초, 1:18.0, S1F 2위, 11월 15일, 3착, 1회, 4두. "
        "게이트 9번 · 1400m. 추천 8·6·10 / 실제 7→2→6. 고스트불릿이 고스트불릿팀과 만납니다."
        "\n사전 모델의 복승 확률은 3–10이 12.3%, 10–8이 10.8%입니다. "
        "실제 복승 배당 범위는 3–10배이며 12월 10일 09:00에 확인합니다. "
        "최종 5두 안에서 1~3착이 나오는 흐름을 봅니다."
        "\n최종 5두 + 1 · 10 → 8 → 3 → 9 → 11 + 7"
        "\n최종 5두 + 2 · 10 → 8 → 3 → 9 → 11 + 7·2"
    )
    runners = {"1": {"name": "세이브퀸"}, "9": {"name": "고스트불릿"}}
    parts = list(article_prose_parts(text, runners))
    assert "".join(part for part, _ in parts) == text
    assert [part for part, kind in parts if kind == "number"] == [
        "1", "4", "9", "5", "3", "8", "6", "10", "7", "2", "6",
        "3", "10", "10", "8",
        "10", "8", "3", "9", "11", "7",
        "10", "8", "3", "9", "11", "7", "2",
    ]
    assert [part for part, kind in parts if kind == "name"] == ["세이브퀸", "고스트불릿"]

    slug = "2026-11-29-seoul-1r"
    detail = BeautifulSoup(archive_client.get(f"/articles/{slug}").content, "html.parser")
    lede = detail.select_one(".race-article-lede")
    assert lede.get_text() == json.loads((_SEED_DIR / f"{slug}.json").read_text())["description"]
    assert [badge["class"][1] for badge in lede.select(".race-article-prose-number")] == [
        "silk-5", "silk-1", "silk-4", "silk-9", "silk-5", "silk-3",
    ]
    assert detail.select_one("#summary .race-article-prose-name").get_text() == "플라잉우노"


def test_reject_invalid_or_excluded_content_before_publishing(tmp_path):
    slug = "2026-11-27-busan-1r"
    original = load_article_files([_SEED_DIR / f"{slug}.json"])[slug]
    sample = tmp_path / "article.json"
    sample.write_text(json.dumps({**original, "description": "검빛 인기도 70점"}))
    with pytest.raises(ValueError, match="외부 명칭"):
        load_article_files([sample])
    sample.write_text(json.dumps({**original, "slug": "../analysis"}))
    with pytest.raises(ValueError, match="slug"):
        load_article_files([sample])

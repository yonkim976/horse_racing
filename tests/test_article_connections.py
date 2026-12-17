from datetime import date, timedelta
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from horse_racing.article_publishing import load_article_files, publish_articles
from horse_racing.db.base import Base
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import Horse, Race, Racecourse, RaceEntry, RaceResult
from horse_racing.web.app import create_app
from horse_racing.web.database import create_web_session_factory
from horse_racing.web.race_articles import (
    load_article,
    load_article_connections,
    load_article_summaries,
)

_DAY = date(2026, 12, 13)


@pytest.fixture
def article_connections_database(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'article-connections.sqlite3'}"
    engine = create_engine_for_url(database_url)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine), create_web_session_factory(database_url)


def _course(meet_code=1, code="seoul", name="서울"):
    return Racecourse(kra_meet_code=meet_code, code=code, name_ko=name)


def _race(course, *, day=_DAY, number=1, status="completed"):
    return Race(
        racecourse=course, race_date_local=day, race_number=number, status=status, distance_m=1200,
    )


def _entry(race, number, name, finish, *, scratched=False, disqualified=False):
    return RaceEntry(
        race=race, horse=Horse(kra_horse_id=f"horse-{number}", name_ko=name),
        horse_number=number, scratched=scratched,
        result=RaceResult(finish_position=finish, disqualified=disqualified),
    )


def _article(slug, label, *, day=_DAY, start_time="11:00"):
    return {
        "slug": slug, "date": day.isoformat(), "race": label, "title": f"{label} 분석",
        "start_time": start_time,
    }


def test_connections_use_article_metadata_and_include_official_podium_ties(
    article_connections_database,
):
    writer, reader = article_connections_database
    slug = "2026-12-12-jeju-1r"
    with writer.begin() as session:
        publish_articles(session, {
            slug: {**_article(slug, "서울 1경주"), "runners": {
                "1": {"name": "우승마"}, "2": {"name": "다른말"}, "9": {"name": "미등록마"},
            }},
        })
        seoul, jeju = _course(), _course(2, "jeju", "제주")
        target = _race(seoul)
        first = _entry(target, 1, "우승마", 1)
        session.add_all([
            _race(jeju), _race(seoul, day=_DAY - timedelta(days=1)), _race(seoul, number=2),
            first, _entry(target, 7, "공동삼위을", 3), _entry(target, 3, "공동삼위갑", 3),
            _entry(target, 2, "준우승마", 2), _entry(target, 4, "사위마", 4),
            _entry(target, 5, "실격마", 3, disqualified=True),
            _entry(target, 6, "취소마", 2, scratched=True),
            _entry(target, 8, "제외마", 91), _entry(target, 10, "미확정마", None),
        ])
        session.flush()
        target_id, first_id = target.id, first.id

    with reader() as session:
        connections = load_article_connections(session, load_article(session, slug), slug)

    assert connections == {
        "race_id": target_id,
        "completed": True,
        "video": ("https://youtu.be/CIOuNpIzCME?t=24", "00:24"),
        "entries": {"1": first_id},
        "results": [
            {"number": "1", "name": "우승마", "finish": 1},
            {"number": "2", "name": "준우승마", "finish": 2},
            {"number": "3", "name": "공동삼위갑", "finish": 3},
            {"number": "7", "name": "공동삼위을", "finish": 3},
        ],
        "related": [],
    }


def test_connections_link_a_scheduled_race_without_showing_unconfirmed_results(
    article_connections_database,
):
    writer, reader = article_connections_database
    with writer.begin() as session:
        target = _race(_course(3, "busan", "부산경남"), status="scheduled")
        empty_race = _race(target.racecourse, number=2, status="scheduled")
        first = _entry(target, 1, "출전마", 1)
        session.add_all([first, empty_race])
        session.flush()
        target_id, first_id, empty_race_id = target.id, first.id, empty_race.id

    with reader() as session:
        for label in ("부경1R", "부산 1경주", "부산경남 1r"):
            article = {**_article("busan", label), "runners": {"1": {"name": "출전마"}}}
            connections = load_article_connections(session, article, "busan")
            assert connections == {
                "race_id": target_id, "completed": False, "video": None,
                "entries": {"1": first_id}, "results": [], "related": [],
            }
        empty_article = _article("busan", "부산 2경주")
        assert load_article_connections(session, empty_article, "busan")["race_id"] == empty_race_id
        missing_article = _article("busan", "부산 3경주")
        assert load_article_connections(session, missing_article, "busan")["race_id"] is None


def test_connections_link_only_single_race_reviews_and_skip_review_video(
    article_connections_database,
):
    writer, reader = article_connections_database
    slug = "2026-12-13-seoul-1r"
    with writer.begin() as session:
        target = _race(_course())
        session.add(_entry(target, 1, "우승마", 1))
        session.flush()
        target_id = target.id

    review = [{"title": "경주 복기", "label": "경주", "paragraphs": ["공식 결과를 확인합니다."]}]
    with reader() as session:
        single = load_article_connections(session, {
            **_article(slug, "서울 1R"), "review": review,
        }, slug)
        multiple = load_article_connections(session, {
            **_article(slug, "서울 1~2R 복기"), "review": review,
        }, slug)

    assert single == {
        "race_id": target_id, "completed": True, "video": None, "entries": {},
        "results": [{"number": "1", "name": "우승마", "finish": 1}], "related": [],
    }
    assert multiple == {
        "race_id": None, "completed": False, "video": None, "entries": {}, "results": [],
        "related": [],
    }


def test_connections_limit_related_published_summaries_to_other_articles(
    article_connections_database,
):
    writer, reader = article_connections_database
    articles = {
        "current": _article("current", "부산 1R"),
        "same-course": _article("same-course", "부경 2R", start_time="11:30"),
        "same-day": _article("same-day", "서울 1R", start_time="10:30"),
        "recent": _article("recent", "제주 1R", day=_DAY - timedelta(days=1)),
        "older": _article("older", "부산경남 1R", day=_DAY - timedelta(days=2)),
    }
    with writer.begin() as session:
        publish_articles(session, articles)

    with reader() as session:
        connections = load_article_connections(session, articles["current"], "current")

    assert connections["related"] == [
        {key: articles[slug][key] for key in ("slug", "title", "race", "date")}
        for slug in ("same-course", "same-day", "recent")
    ]


def test_archive_summaries_include_video_only_for_matching_previews(article_connections_database):
    writer, reader = article_connections_database
    preview = _article("first-preview", "서울 1경주")
    review = {
        **_article("first-review", "서울 1R"),
        "review": [{"title": "경주 복기", "label": "경주", "paragraphs": ["공식 결과"]}],
    }
    other_day = _article("previous-preview", "서울 1R", day=_DAY - timedelta(days=1))
    other_course = _article("another-course", "제주 1R")
    with writer.begin() as session:
        publish_articles(session, {
            article["slug"]: article for article in (preview, review, other_day, other_course)
        })

    with reader() as session:
        cards = {card["slug"]: card for card in load_article_summaries(session, include_picks=True)}
        admin_cards = load_article_summaries(session)

    assert [(slug, card["is_review"]) for slug, card in cards.items() if card["is_review"]] == [
        ("first-review", True),
    ]
    assert {slug: card["video"] for slug, card in cards.items() if card["video"]} == {
        "first-preview": ("https://youtu.be/CIOuNpIzCME?t=24", "00:24"),
    }
    assert all("is_review" not in card and "video" not in card for card in admin_cards)


def test_public_edition_leads_with_available_preview_and_opens_its_chapter(
    article_connections_database, monkeypatch,
):
    writer, reader = article_connections_database
    monkeypatch.setattr("horse_racing.web.app.today_seoul", lambda: _DAY + timedelta(days=1))
    slug = "2026-12-13-seoul-3r"
    seed = Path("src/horse_racing/web/data/race_articles/2026-11-27-busan-1r.json")
    preview = {
        **load_article_files([seed])[seed.stem],
        **_article(slug, "서울 3R"), "date_label": "12월 13일 일요일",
    }
    with writer.begin() as session:
        publish_articles(session, {slug: preview})
        race = _race(_course(), number=3)
        session.add(_entry(race, 3, "우승마", 1))
        session.flush()
        race_id = race.id

    with TestClient(create_app(session_factory=reader)) as client:
        index = BeautifulSoup(client.get("/articles").content, "html.parser")
        assert index.select_one("[data-initial-day]")["data-initial-day"] == _DAY.isoformat()
        assert index.select_one(".edition-actions a")["href"] == f"/articles/{slug}"
        assert index.select_one('#edition-notes a[href^="/racing-data/"]')
        assert index.select_one('[data-article-kind="preview"]')
        detail = BeautifulSoup(client.get(f"/articles/{slug}").content, "html.parser")
        assert detail.select_one(".race-article-back")["href"] == "/articles#day-2026-12-13"
        assert detail.select_one(f'a[href="/races/{race_id}?view=full"]')
        assert "우승마" in detail.select_one(".article-reading-podium").get_text()
        for link in (
            index.select_one(".edition-lead .edition-video"),
            index.select_one(".race-articles-list .edition-video"),
            detail.select_one("#article-video a"),
        ):
            assert link["target"] == "_blank"
            assert "noopener" in link["rel"]
            assert link["href"] == "https://youtu.be/CIOuNpIzCME?t=378"


def test_empty_edition_still_has_reading_and_video_links(article_connections_database):
    _, reader = article_connections_database
    with TestClient(create_app(session_factory=reader)) as client:
        page = BeautifulSoup(client.get("/articles").content, "html.parser")
    assert not page.select(".edition-lead")
    assert len(page.select(".race-articles-empty-day")) == 3
    assert page.select_one('.race-articles-empty-day a[href="/racing-guide"]')
    assert page.select_one('.race-articles-empty-day a[href^="https://youtu.be/"]')


@pytest.mark.parametrize(
    ("headers", "layout"),
    [
        ({"user-agent": "Mozilla/5.0"}, "desktop"),
        ({"user-agent": "Mozilla/5.0 iPhone"}, "mobile"),
        ({"X-Analysis-Fragment": "workspace"}, None),
    ],
    ids=["desktop", "mobile", "workspace-fragment"],
)
def test_prediction_article_menu_follows_selected_race(
    article_connections_database, headers, layout,
):
    writer, reader = article_connections_database
    published_slug = "prediction-menu-published"
    unpublished_slug = "2026-12-13-seoul-2r"
    tabs = ["forecast", "field", "records", "overview", "pace", "memo"]
    seed = Path("src/horse_racing/web/data/race_articles/2026-11-27-busan-1r.json")
    article = {
        **load_article_files([seed])[seed.stem],
        **_article(published_slug, "서울 1경주"),
        "date_label": "12월 13일 일요일",
    }
    with writer.begin() as session:
        seoul, jeju = _course(), _course(2, "jeju", "제주")
        published_race = _race(seoul)
        unpublished_race = _race(seoul, number=2)
        other_venue = _race(jeju)
        other_date = _race(seoul, day=_DAY + timedelta(days=1))
        session.add_all([published_race, unpublished_race, other_venue, other_date])
        publish_articles(session, {published_slug: article})
        session.flush()
        published_id, unpublished_id, other_venue_id, other_date_id = (
            published_race.id, unpublished_race.id, other_venue.id, other_date.id,
        )

    with TestClient(create_app(session_factory=reader)) as client:
        assert client.get(f"/articles/{published_slug}").status_code == 200
        assert client.get(f"/articles/{unpublished_slug}").status_code == 404

        for race_id, active_tab, expected_href in (
            (published_id, "forecast", f"/articles/{published_slug}"),
            (unpublished_id, "field", "/articles"),
            (other_venue_id, "records", "/articles"),
            (other_date_id, "overview", "/articles"),
            (published_id, "memo", f"/articles/{published_slug}"),
            (None, "forecast", "/articles"),
        ):
            params = {"tab": active_tab}
            if race_id is None:
                params["date"] = (_DAY + timedelta(days=2)).isoformat()
            else:
                params["race_id"] = str(race_id)
            response = client.get("/analysis", params=params, headers=headers)
            assert response.status_code == 200
            document = BeautifulSoup(response.text, "html.parser")
            if layout is None:
                assert response.headers["X-Analysis-Fragment"] == "workspace"
                assert document.html is None
            else:
                assert document.html["data-layout"] == layout

            workspace = document.select_one("[data-race-workspace]")
            assert workspace["data-race-id"] == (str(race_id) if race_id else "")
            article_links = workspace.select("a.ra-article-link")
            assert [link["href"] for link in article_links] == [expected_href]
            article_link = article_links[0]
            assert article_link.get_text(strip=True) == (
                "분석글 목록" if expected_href == "/articles" else "분석글"
            )
            assert not article_link.has_attr("data-analysis-tab")
            assert not article_link.has_attr("aria-current")

            if race_id is None:
                assert workspace.select_one(".ra-empty .ra-article-link") is article_link
                assert not workspace.select("[data-analysis-tab]")
            else:
                nav = workspace.select_one(".ra-section-nav")
                assert nav.select_one(".ra-article-link") is article_link
                tab_links = nav.select("[data-analysis-tab]")
                assert [link["data-analysis-tab"] for link in tab_links] == tabs
                assert nav.select_one('[aria-current="page"]')["data-analysis-tab"] == active_tab

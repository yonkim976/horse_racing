from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from horse_racing.db.base import Base
from horse_racing.db.models import (
    Horse,
    Jockey,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.web.horse_stats import load_stats

TODAY = date(2026, 12, 14)


@pytest.fixture
def records():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        horse = Horse(kra_horse_id="010001", name_ko="회색별")
        course = Racecourse(kra_meet_code=3, code="BUSAN", name_ko="부산")
        jockey = Jockey(kra_jockey_id="01001", name_ko="김기수")
        session.add_all([horse, course, jockey])
        session.flush()

        def add(
            day,
            position=None,
            *,
            status="completed",
            number=4,
            horse_number=7,
            scratches=False,
            with_result=True,
            jockey_present=True,
            distance=1200,
            condition="건조",
            milliseconds=None,
            weight=473,
            remark=None,
            disqualified=False,
        ):
            race = Race(
                racecourse=course,
                race_date_local=TODAY + timedelta(days=day),
                race_number=number,
                distance_m=distance,
                track_condition=condition,
                status=status,
            )
            entry = RaceEntry(
                horse=horse,
                race=race,
                horse_number=horse_number,
                jockey=jockey if jockey_present else None,
                body_weight_kg=weight,
                scratched=scratches,
            )
            session.add(entry)
            if with_result:
                session.add(
                    RaceResult(
                        race_entry=entry,
                        finish_position=position,
                        finish_time_ms=milliseconds,
                        rank_remark=remark,
                        disqualified=disqualified,
                    )
                )
            session.flush()
            return race

        yield session, horse.id, add
    engine.dispose()


def test_official_starts_and_breakdowns(records):
    session, horse_id, add = records
    winner = add(0, 1, milliseconds=78000)
    add(-1, 2, distance=1400, condition="다습")
    add(-2, 3, condition=None, jockey_present=False, weight=None)
    add(-3, 92)
    add(-4, 92, remark="주행 중지", scratches=True)
    add(-5, 91, remark="실격", scratches=True)
    add(-6, 1, disqualified=True)
    add(-7, None, milliseconds=84000)
    add(-8, 93)
    add(-9, 94)
    add(-10, 93, remark="출발제외")
    add(-11, 95)
    add(-12, 99)
    add(-13, 2, scratches=True)
    add(-14, 1, status="cancelled")
    add(-15, 3, status="scheduled")
    add(-16, None)
    add(-17, with_result=False)
    add(-18, 98)
    add(1, 1)

    stats = load_stats(session, horse_id, TODAY)
    assert [stats[key] for key in ("starts", "wins", "seconds", "thirds")] == [8, 1, 1, 1]
    assert stats["rows"][0] == {
        "race_id": winner.id,
        "date": "2026-12-14",
        "course": "부산",
        "number": 4,
        "distance": 1200,
        "finish": 1,
        "result": "1위",
        "jockey": "김기수",
        "jockey_id": "01001",
        "trainer": "—",
        "trainer_id": None,
        "owner": "—",
        "owner_id": None,
        "number_in_race": 7,
        "grade": "—",
        "margin": "-",
        "time": "1:18.0",
        "condition": "건조",
        "weight": 473,
    }
    assert [row["finish"] for row in stats["rows"]] == [1, 2, 3, None, None, None, None, None]
    assert [row["result"] for row in stats["rows"]] == [
        "1위",
        "2위",
        "3위",
        "주행중지",
        "주행중지",
        "실격",
        "실격",
        "—",
    ]
    assert stats["rows"][2]["weight"] is None
    assert stats["rows"][2]["jockey"] == stats["rows"][2]["condition"] == "—"
    assert stats["distances"] == [
        {"label": "1,200m", "starts": 7, "wins": 1, "seconds": 0, "thirds": 1},
        {"label": "1,400m", "starts": 1, "wins": 0, "seconds": 1, "thirds": 0},
    ]
    assert stats["conditions"] == [
        {"label": "건조", "starts": 6, "wins": 1, "seconds": 0, "thirds": 0},
        {"label": "다습", "starts": 1, "wins": 0, "seconds": 1, "thirds": 0},
    ]
    assert stats["jockeys"] == [
        {"label": "김기수", "starts": 7, "wins": 1, "seconds": 1, "thirds": 0},
    ]
    assert stats["upcoming"] is None


def test_future_card_and_article_links_use_official_identity(records):
    session, horse_id, add = records
    add(1, status="scheduled", with_result=False, number=1, scratches=True)
    add(1, status="cancelled", with_result=False, number=2)
    next_race = add(2, status="scheduled", with_result=False, number=8, horse_number=6)
    add(3, status="scheduled", with_result=False)
    add(0, status="scheduled", with_result=False, number=7)
    for day in (-1, -2, -3, -4):
        add(day, 1)

    def article(slug, day, *, label="부경 4경주", runner="7", name="회색별"):
        session.add(
            RaceArticle(
                slug=slug,
                race_date=TODAY + timedelta(days=day),
                content={
                    "title": slug,
                    "race": label,
                    "runners": {runner: {"name": name}},
                    "paragraphs": ["본문"],
                },
            )
        )

    article("next-card", 2, label="부산8R", runner="6")
    article("wrong-future-horse-number", 2, label="부산 8R")
    article("wrong-horse-name", -1, name="동명이마")
    article("wrong-course", -1, label="서울 4R")
    article("wrong-race", -1, label="부산 5R")
    article("no-confirmed-card", -5)
    for slug, day in (("newest", -1), ("second", -2), ("third", -3), ("oldest", -4)):
        article(slug, day)
    session.commit()

    queries = []

    def record_query(_conn, _cursor, statement, _params, _ctx, _many):
        queries.append(statement)

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", record_query)
    try:
        stats = load_stats(session, horse_id, TODAY)
    finally:
        event.remove(engine, "before_cursor_execute", record_query)

    assert stats["upcoming"] == {
        "race_id": next_race.id,
        "date": "2026-12-16",
        "course": "부산",
        "number": 8,
        "distance": 1200,
    }
    assert stats["links"] == [
        {"slug": "next-card", "title": "next-card", "date": "2026-12-16"},
        {"slug": "newest", "title": "newest", "date": "2026-12-13"},
        {"slug": "second", "title": "second", "date": "2026-12-12"},
    ]
    assert len(queries) == 3
    assert all(query.lstrip().upper().startswith("SELECT") for query in queries)
    assert "race_articles.content AS" not in queries[-1]


def test_empty_records_do_not_flush_pending_changes(records):
    session, horse_id, _add = records
    session.add(Horse(kra_horse_id="010001", name_ko="중복 등록번호"))
    assert load_stats(session, horse_id, TODAY) == {
        "starts": 0,
        "wins": 0,
        "seconds": 0,
        "thirds": 0,
        "rows": [],
        "distances": [],
        "conditions": [],
        "jockeys": [],
        "upcoming": None,
        "links": [],
    }


def test_next_start_today_respects_clock_and_scratches(records):
    session, horse_id, add = records
    past = add(0, status="scheduled", with_result=False, number=1)
    past.scheduled_at_ms = 1000
    scratched = add(0, status="scheduled", with_result=False, number=2, scratches=True)
    scratched.scheduled_at_ms = 2000
    next_race = add(0, status="scheduled", with_result=False, number=3)
    next_race.scheduled_at_ms = 3000
    session.flush()
    assert load_stats(session, horse_id, TODAY, now_ms=1500)["upcoming"]["number"] == 3
    assert load_stats(session, horse_id, TODAY, now_ms=3000)["upcoming"] is None

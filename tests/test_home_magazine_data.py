from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from horse_racing.db.base import Base
from horse_racing.db.models import (
    Horse,
    ModelPrediction,
    PredictionRun,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.web.formatting import SEOUL
from horse_racing.web.home_page import load_home_data, load_home_recent_race, load_home_results

TODAY = date(2026, 12, 13)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    reads = []

    @event.listens_for(engine, "before_cursor_execute")
    def count_reads(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().startswith("SELECT"):
            reads.append(statement)

    with Session(engine) as session:
        yield session, reads
    engine.dispose()


def _ms(hour, minute=0, *, day=TODAY):
    moment = datetime.combine(day, time(hour, minute), tzinfo=SEOUL)
    return int(moment.timestamp() * 1000)


def _race(session, course, number, *, hour=None, minute=0, day=TODAY, **fields):
    race = Race(
        racecourse=course,
        race_date_local=day,
        race_number=number,
        scheduled_at_ms=_ms(hour, minute, day=day) if hour is not None else None,
        distance_m=1300,
        **fields,
    )
    session.add(race)
    return race


def _entry(session, race, number, name, *, scratched=False):
    horse = Horse(kra_horse_id=name, name_ko=name)
    entry = RaceEntry(race=race, horse=horse, horse_number=number, scratched=scratched)
    session.add(entry)
    return entry


def _run(session, key, at, *, mode="live"):
    run = PredictionRun(
        public_id=key,
        experiment_run_id=key,
        model_type="home-test",
        dataset_version="home-test",
        as_of_policy="home-test",
        race_date_local=TODAY,
        feature_cutoff_at_ms=at,
        published_at_ms=at,
        publication_mode=mode,
        model_artifact_sha256="a" * 64,
        feature_hash="b" * 64,
        predictions_sha256=key.ljust(64, "0"),
    )
    session.add(run)
    return run


def _prediction(session, run, entry, win, top3):
    session.add(ModelPrediction(
        prediction_run=run,
        race_id=entry.race_id,
        race_entry_id=entry.id,
        horse_number=entry.horse_number,
        prob_win=win,
        prob_top2=(win + top3) / 2,
        prob_top3=top3,
    ))


def _article(session, slug, label, *, day=TODAY):
    session.add(RaceArticle(
        slug=slug,
        race_date=day,
        content={"race": label, "title": "경주 분석", "description": "첫 문장. 둘째 문장."},
    ))


def test_home_previews_batch_first_five_races_and_live_win_leaders(db):
    session, reads = db
    seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    jeju = Racecourse(kra_meet_code=2, code="JEJU", name_ko="제주")
    busan = Racecourse(kra_meet_code=3, code="BUSAN", name_ko="부산경남")
    first = _race(session, seoul, 2, hour=12, minute=10)
    second = _race(session, jeju, 2, hour=12, minute=10, grade="제5등급")
    third = _race(session, busan, 1, hour=12, minute=20)
    fourth = _race(session, seoul, 3, hour=13)
    _race(session, seoul, 4, hour=14)
    _race(session, seoul, 5)
    _race(session, seoul, 1, hour=11, minute=59)
    _race(session, jeju, 1, hour=12, minute=1, grade="한1등급")
    _race(session, seoul, 6, hour=12, minute=5, status="cancelled")
    _race(session, seoul, 1, hour=10, day=TOMORROW)
    _article(session, "today-busan-1r", "부산경남 1경주")
    _article(session, "today-seoul-4r", "서울 4경주")
    first_entries = [
        _entry(session, first, number, f"서울말{number}", scratched=number == 5)
        for number in range(1, 6)
    ]
    historical_only = _entry(session, second, 1, "제주말")
    old_busan_entry = _entry(session, third, 1, "부산말1")
    scratched_busan_entry = _entry(session, third, 2, "부산말2", scratched=True)
    zero_entry = _entry(session, fourth, 1, "확률0말")
    session.flush()

    old = _run(session, "earlier-live", _ms(10))
    live = _run(session, "latest-live", _ms(11))
    historical = _run(session, "historical", _ms(11, 40), mode="historical")
    future = _run(session, "future-live", _ms(12, 1))
    _prediction(session, old, first_entries[0], 0.92, 0.95)
    _prediction(session, old, old_busan_entry, 0.80, 0.95)
    for entry, win, top3 in zip(
        first_entries, [0.2412, 0.4243, 0.1301, 0.1301, 0.80],
        [0.72, 0.50, 0.65, 0.25, 0.90], strict=True,
    ):
        _prediction(session, live, entry, win, top3)
    _prediction(session, live, scratched_busan_entry, 1.0, 1.0)
    _prediction(session, live, zero_entry, 0.0, 0.0)
    _prediction(session, historical, first_entries[2], 0.88, 0.95)
    _prediction(session, historical, historical_only, 0.88, 0.95)
    _prediction(session, future, first_entries[0], 0.99, 1.0)
    session.flush()
    reads.clear()

    home = load_home_data(session, today=TODAY, now_ms=_ms(12))

    assert len(reads) <= 4
    assert home.race_date == TODAY
    assert home.race_is_today
    assert home.prediction_published
    assert home.next_change_ms == _ms(12, 11)
    assert len(home.races) == 6
    assert [preview.race for preview in home.previews] == home.races[:5]
    assert [(item.meet, item.race.number) for item in home.previews] == [
        (1, 2), (2, 2), (3, 1), (1, 3), (1, 4),
    ]
    featured, second_preview, third_preview, fourth_preview, fifth_preview = home.previews
    assert featured.article is home.featured_article is None
    assert [(item.number, item.name, item.percent) for item in featured.leaders] == [
        (2, "서울말2", 42.4), (1, "서울말1", 24.1), (3, "서울말3", 13.0),
    ]
    assert second_preview.leaders == []
    assert third_preview.race.course == "부산"
    assert third_preview.article["href"] == "/articles/today-busan-1r"
    assert third_preview.article["watch_point"] == "첫 문장."
    assert third_preview.leaders == []
    assert [item.percent for item in fourth_preview.leaders] == [0.0]
    assert fifth_preview.article["href"] == "/articles/today-seoul-4r"
    assert fifth_preview.leaders == []


def test_home_previews_use_next_race_day_after_today_finishes(db):
    session, _ = db
    course = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    _race(session, course, 1, hour=11, status="completed")
    _race(session, course, 1, day=TOMORROW, hour=11)
    _race(session, course, 1, day=TOMORROW + timedelta(days=1), hour=11)
    _article(session, "tomorrow-seoul-1r", "서울 1경주", day=TOMORROW)
    session.flush()

    home = load_home_data(session, today=TODAY, now_ms=_ms(12))

    assert home.race_date == TOMORROW
    assert not home.race_is_today
    assert home.highlight_date == TODAY
    assert len(home.previews) == 1
    assert home.previews[0].race == home.races[0]
    assert home.previews[0].article is home.featured_article
    assert home.featured_article["href"] == "/articles/tomorrow-seoul-1r"


def test_home_completed_results_limit_races_before_collecting_dead_heat_winners(db):
    session, reads = db
    seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    jeju = Racecourse(kra_meet_code=2, code="JEJU", name_ko="제주")
    busan = Racecourse(kra_meet_code=3, code="BUSAN", name_ko="부산경남")
    _article(session, "today-busan-6r", "부산 6경주")
    for number in range(1, 6):
        race = _race(session, seoul, number, hour=10 + number, status="completed")
        session.add(RaceResult(
            race_entry=_entry(session, race, 1, f"서울우승마{number}"),
            finish_position=1,
            finish_time_ms=75200,
        ))
    dead_heat = _race(
        session, busan, 6, hour=12, status="completed", actual_start_at_ms=_ms(16),
        race_name="제10회 마필로그배(G2)",
    )
    _race(session, seoul, 7, hour=17, status="completed")
    for race, position, scratched, disqualified, name, number, time_ms in (
        (dead_heat, 1, False, False, "공동우승4", 4, 75200),
        (dead_heat, 1, False, False, "공동우승2", 2, None),
        (dead_heat, 1, True, False, "출전취소동착", 1, 75200),
        (dead_heat, 1, False, True, "실격동착", 3, 75200),
        (_race(session, seoul, 8, hour=18, status="completed"),
         2, False, False, "우승기록없음", 1, 75200),
        (_race(session, jeju, 1, hour=19, status="completed", grade="한1등급"),
         1, False, False, "퇴역경주우승마", 1, 75200),
        (_race(session, seoul, 9, hour=20, status="cancelled"),
         1, False, False, "취소경주우승마", 1, 75200),
        (_race(session, seoul, 1, hour=14, day=TOMORROW, status="completed"),
         1, False, False, "미래경주우승마", 1, 75200),
    ):
        session.add(RaceResult(
            race_entry=_entry(session, race, number, name, scratched=scratched),
            finish_position=position,
            finish_time_ms=time_ms,
            disqualified=disqualified,
        ))
    session.flush()
    reads.clear()

    results = load_home_results(session, today=TODAY)

    assert len(reads) <= 3
    assert [(item.date, item.course, item.number) for item in results] == [
        (TODAY, "부산", 6), *((TODAY, "서울", number) for number in range(5, 1, -1)),
    ]
    latest = results[0]
    assert latest.title == "마필로그배"
    assert latest.distance == "1,300m"
    assert latest.article_href == "/articles/today-busan-6r"
    assert latest.result_href == f"/races/{dead_heat.id}"
    assert [(winner.number, winner.name, winner.time) for winner in latest.winners] == [
        (2, "공동우승2", None), (4, "공동우승4", "1:15.2"),
    ]
    assert load_home_recent_race(session, today=TODAY) is None


def test_home_completed_results_return_only_latest_date_with_known_winners(db):
    session, _ = db
    seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    older_day = TODAY - timedelta(days=7)
    _race(session, seoul, 1, hour=11, status="completed")
    yesterday_race = _race(session, seoul, 1, day=YESTERDAY, status="completed")
    older_race = _race(session, seoul, 1, day=older_day, status="completed")
    for race, name in [(yesterday_race, "직전우승마"), (older_race, "지난주우승마")]:
        session.add(RaceResult(
            race_entry=_entry(session, race, 1, name),
            finish_position=1,
        ))
    session.flush()

    results = load_home_results(session, today=TODAY)

    assert len(results) == 1
    assert results[0].date == YESTERDAY
    assert results[0].winners[0].name == "직전우승마"
    assert results[0] == load_home_recent_race(session, today=TODAY)
    assert load_home_results(session, today=older_day - timedelta(days=1)) == []

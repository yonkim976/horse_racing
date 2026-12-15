from datetime import date, timedelta
from itertools import count

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from horse_racing.db.base import Base
from horse_racing.db.models import (
    Horse,
    HorseProfileSnapshot,
    Jockey,
    Owner,
    Race,
    Racecourse,
    RaceEntry,
    RaceResult,
    Trainer,
    TrainerIdentityResolution,
)
from horse_racing.web import entities
from horse_racing.web.people_stats import load_people_stats

TODAY = date(2024, 3, 31)
PEOPLE = {"jockeys": "080001", "trainers": "070001", "owners": "050001"}


@pytest.fixture
def records(monkeypatch):
    monkeypatch.setattr(entities, "today_seoul", lambda: TODAY)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        course = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
        horses = [Horse(kra_horse_id=f"H{index:02d}", name_ko="같은마명") for index in range(12)]
        jockey = Jockey(kra_jockey_id=PEOPLE["jockeys"], name_ko="기수")
        trainer = Trainer(kra_trainer_id=PEOPLE["trainers"], name_ko="조교사")
        owner = Owner(kra_owner_id=PEOPLE["owners"], name_ko="마주")
        session.add_all([course, *horses, jockey, trainer, owner])
        race_numbers = count(1)

        def add(
            day,
            place=1,
            *,
            horse=horses[0],
            race=None,
            horse_number=1,
            scratched=False,
            status="completed",
            with_result=True,
            **overrides,
        ):
            if race is None:
                race = Race(
                    racecourse=course, race_date_local=day, race_number=next(race_numbers),
                    distance_m=1200, status=status,
                )
            participants = {"jockey": jockey, "trainer": trainer, "owner": owner}
            for key in ("jockey", "trainer", "owner"):
                if key in overrides:
                    participants[key] = overrides.pop(key)
            entry = RaceEntry(
                race=race, horse=horse, horse_number=horse_number, scratched=scratched,
                **participants,
            )
            if with_result:
                entry.result = RaceResult(finish_position=place, **overrides)
            session.add(entry)
            return race

        yield session, add, horses
    engine.dispose()


def _detail(session, kind):
    detail = entities.load_entity_detail(session, kind_slug=kind, official_id=PEOPLE[kind])
    assert detail is not None
    return detail


@pytest.mark.parametrize("kind", PEOPLE)
def test_people_performance_uses_verified_starts_with_rolling_calendar_boundaries(records, kind):
    session, add, horses = records
    latest = add(TODAY)
    add(date(2024, 3, 30), 2, horse=horses[1])
    add(date(2024, 3, 29), 1, disqualified=True)
    add(date(2024, 3, 28), 93, rank_remark="주행 중지")
    add(date(2024, 3, 27), None, disqualified=True)
    add(date(2024, 2, 29), 3)
    add(date(2024, 2, 28), 4)
    add(date(2023, 3, 31), 2)
    add(date(2023, 3, 30), 1)
    add(TODAY + timedelta(days=1))
    add(TODAY, status="scheduled")
    add(TODAY, status="cancelled")
    add(TODAY, scratched=True)
    add(TODAY, 93)
    add(TODAY, 92, rank_remark="출발 제외")
    add(TODAY, 99, disqualified=True)
    add(TODAY, 95)
    add(TODAY, None)
    add(TODAY, with_result=False)
    session.commit()

    stats = load_people_stats(session, _detail(session, kind))

    assert stats["as_of"] == "2024-03-31"
    assert [(row.label, row.stats.starts, row.stats.wins) for row in stats["years"]] == [
        ("2024년", 7, 1), ("2023년", 2, 1),
    ]
    assert stats["career"] == {
        "starts": 9, "wins": 2, "seconds": 2, "thirds": 1,
        "win_rate": "22.2%", "quinella_rate": "44.4%", "place_rate": "55.6%",
    }
    assert [
        (row["key"], row["start"], row["starts"], row["place_rate"]) for row in stats["periods"]
    ] == [
        ("month", "2024-02-29", 6, "50.0%"),
        ("year", "2023-03-31", 8, "50.0%"),
        ("career", None, 9, "55.6%"),
    ]
    assert stats["recent"][0] == {
        "race_id": latest.id, "date": "2024-03-31", "course": "서울",
        "number": latest.race_number, "horse_name": horses[0].name_ko, "official_id": "H00",
        "finish": 1, "result": "1위",
    }
    assert [row["result"] for row in stats["recent"]] == ["1위", "2위", "실격", "주행중지", "실격"]
    assert [row["finish"] for row in stats["recent"]] == [1, 2, None, None, None]
    assert [(horse["official_id"], horse["starts"]) for horse in stats["horses"]] == [
        ("H00", 8), ("H01", 1),
    ]


def test_trainer_includes_only_confirmed_alias_starts(records):
    session, add, horses = records
    for index, status in enumerate(("confirmed", "official_id_candidate"), 1):
        alias = Trainer(kra_trainer_id=f"TEMP{index}", name_ko="이전조교사명")
        session.add(alias)
        session.flush()
        session.add(TrainerIdentityResolution(
            temporary_trainer_ref=alias.kra_trainer_id, official_tr_no=PEOPLE["trainers"],
            source_name_ko=alias.name_ko, canonical_name_ko="조교사", resolution_status=status,
            matched_race_rows=1, source_reference="test", reviewed_on=TODAY,
        ))
        add(TODAY, index, horse=horses[index], trainer=alias)
    session.commit()

    stats = load_people_stats(session, _detail(session, "trainers"))

    assert [row.horse_id for row in _detail(session, "trainers").history] == ["H01"]
    assert stats["career"]["starts"] == stats["career"]["wins"] == 1
    assert [row["official_id"] for row in stats["recent"]] == ["H01"]
    assert [row["official_id"] for row in stats["horses"]] == ["H01"]


def test_owner_ranks_historical_entries_with_fixed_read_only_queries(records):
    session, add, horses = records
    other_owner = Owner(kra_owner_id="050002", name_ko="새마주")
    session.add(HorseProfileSnapshot(
        horse=horses[0], observed_at_ms=1, owner_kra_id=other_owner.kra_owner_id,
    ))
    old_day = date(2022, 7, 1)
    for _ in range(201):
        add(old_day, 5)
    race = add(TODAY, 5)
    add(TODAY, 2, race=race, horse=horses[1], horse_number=2, jockey=None)
    for horse in horses[2:]:
        add(old_day, 1, horse=horse)
    add(TODAY, 1, owner=other_owner)
    session.commit()
    detail = _detail(session, "owners")
    assert len(detail.history) == 200

    add(TODAY, 1)  # A profile read must never flush pending rows into the database.
    statements = []

    def before_execute(_connection, _cursor, sql, *_args):
        statements.append(sql.lstrip().split(maxsplit=1)[0])

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", before_execute)
    try:
        stats = load_people_stats(session, detail)
    finally:
        event.remove(engine, "before_cursor_execute", before_execute)

    assert statements == ["SELECT", "SELECT", "SELECT"]
    assert stats["career"]["starts"] == 213
    assert [(row["race_id"], row["official_id"]) for row in stats["recent"][:2]] == [
        (race.id, "H00"), (race.id, "H01"),
    ]
    expected_horse_ids = [f"H{index:02d}" for index in range(10)]
    assert [row["official_id"] for row in stats["horses"]] == expected_horse_ids
    assert stats["horses"][0] == {
        "name": "같은마명", "official_id": "H00", "starts": 202,
        "wins": 0, "seconds": 0, "thirds": 0,
        "win_rate": "0.0%", "quinella_rate": "0.0%", "place_rate": "0.0%",
    }


def test_no_starts_returns_empty_lists_and_unavailable_rates(records):
    session, _, _ = records
    session.commit()

    stats = load_people_stats(session, _detail(session, "jockeys"))

    assert stats["career"] == {
        "starts": 0, "wins": 0, "seconds": 0, "thirds": 0,
        "win_rate": "—", "quinella_rate": "—", "place_rate": "—",
    }
    assert len(stats["periods"]) == 3
    assert stats["recent"] == stats["horses"] == []

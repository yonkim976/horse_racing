from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from horse_racing.db.base import Base
from horse_racing.db.models import (
    Horse,
    OddsSnapshot,
    Race,
    Racecourse,
    RaceEntry,
    RaceResult,
    RaceSectionResult,
)
from horse_racing.web.formatting import format_finish_position
from horse_racing.web.race_page import load_race_page


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _race(course: Racecourse, number: int, grade: str, *, race_id: int | None = None) -> Race:
    return Race(
        id=race_id,
        racecourse=course,
        race_date_local=date(2026, 12, 6),
        race_number=number,
        distance_m=2300 if course.kra_meet_code == 1 else 1000,
        grade=grade,
        status="completed",
    )


def _runner(race: Race, number: int, place: int, *, scratched: bool = False, **result) -> RaceEntry:
    return RaceEntry(
        race=race,
        horse=Horse(kra_horse_id=f"official-{number}", name_ko=f"출전마 {number}"),
        horse_number=number,
        scratched=scratched,
        result=RaceResult(finish_position=place, **result),
    )


@pytest.mark.parametrize(
    ("position", "label"),
    [
        (91, "실격"),
        (92, "주행중지"),
        (93, "출전제외"),
        (94, "출전제외"),
        (95, "출전취소"),
        (98, "경주불성립"),
        (99, "경주취소"),
    ],
)
def test_kra_special_finish_code_remains_visible(position, label):
    assert format_finish_position(position, show_code=True) == (
        f"{position} · {label}",
        1_000 + position,
        True,
    )


@pytest.mark.parametrize(
    ("code", "scratched", "official_result"),
    [
        (92, False, {"rank_remark": "주행중지"}),
        (94, True, {"rank_remark": "주행 중지"}),
        (94, True, {"margin_text": "0  주행중지"}),
    ],
)
def test_official_stop_is_consistent_in_results_and_final_section(
    session, code, scratched, official_result
):
    seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    race = _race(seoul, 9, "혼OPEN", race_id=55612)
    stopped = _runner(race, 6, code, scratched=scratched, **official_result)
    stopped.horse.name_ko = "글로벌히트"
    winner = _runner(race, 11, 1, finish_time_ms=144_100)
    session.add_all(
        [
            stopped,
            winner,
            _runner(race, 3, 2, finish_time_ms=144_300),
            RaceSectionResult(
                race_entry=winner, section_code="S1F", position=1, elapsed_time_ms=14_000
            ),
        ]
    )
    session.flush()

    page = load_race_page(session, race_id=race.id)

    result_by_number = {row.horse_number: row for row in page.entries}
    section_by_number = {row.horse_number: row for row in page.section_rows}
    assert result_by_number[6].finish_position == f"{code} · 주행중지"
    assert result_by_number[6].special_outcome
    assert section_by_number[6].finish_position == f"{code} · 주행중지"
    assert section_by_number[6].cells[-1].position == f"{code} · 주행중지"
    assert result_by_number[3].finish_position == "2위"
    assert section_by_number[3].cells[-1].position == "2위"
    assert stopped.result.finish_position == code


def test_third_place_dead_heat_keeps_each_stored_winning_dividend(session):
    seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
    race = _race(seoul, 9, "혼OPEN")
    finishes = [(9, 1), (2, 2), (4, 3), (11, 3), (6, 5)]
    session.add_all([_runner(race, number, place) for number, place in finishes])
    session.flush()
    stored = {
        "QPL": {
            "2-9": 1.9,
            "4-9": 4.5,
            "2-4": 4.2,
            "9-11": 6.2,
            "2-11": 7.6,
            "4-11": 8.8,
        },
        "TLA": {"2-4-9": 9.4, "2-9-11": 12.3},
        "TRI": {"9-2-4": 19.8, "9-2-11": 24.1},
    }
    for pool, selections in {
        **stored,
        "QPL": {**stored["QPL"], "6-11": 15.7},
        "TLA": {**stored["TLA"], "4-9-11": 29.8},
        "TRI": {**stored["TRI"], "9-4-11": 54.5},
    }.items():
        session.add_all(
            [
                OddsSnapshot(
                    race_id=race.id,
                    bet_type=pool,
                    selection_key=selection,
                    odds=odds,
                    observed_at_ms=200,
                )
                for selection, odds in selections.items()
            ]
        )
    session.add(
        OddsSnapshot(
            race_id=race.id,
            bet_type="TRI",
            selection_key="9-2-11",
            odds=123.4,
            observed_at_ms=100,
        )
    )
    session.flush()

    page = load_race_page(session, race_id=race.id)

    assert {
        pool.bet_type: {row.selection: row.odds for row in pool.rows} for pool in page.dividends
    } == {
        pool: {selection: f"{odds:g}배" for selection, odds in selections.items()}
        for pool, selections in stored.items()
    }
    assert page.dividend_board["pools"]["TLA"]["winners"] == ["2-4-9", "2-9-11"]
    assert page.dividend_board["pools"]["TRI"]["winners"] == ["9-2-4", "9-2-11"]


def test_jeju_navigation_skips_retired_halla_races(session):
    jeju = Racecourse(kra_meet_code=2, code="JEJU", name_ko="제주")
    previous = _race(jeju, 1, "제6등급")
    retired_before = _race(jeju, 2, "한3등급")
    current = _race(jeju, 3, "제5등급")
    retired_after = _race(jeju, 4, "한OPEN")
    following = _race(jeju, 5, "제4등급")
    session.add_all([previous, retired_before, current, retired_after, following])
    session.flush()

    page = load_race_page(session, race_id=current.id)

    assert page.prev_race_id == previous.id
    assert page.next_race_id == following.id
    assert load_race_page(session, race_id=retired_after.id) is None

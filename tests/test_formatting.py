from datetime import date

from horse_racing.web.formatting import (
    adjacent_dates,
    age_years,
    display_race_title,
    dividend_label,
    format_age,
    format_finish_position,
    format_margin,
    format_rating,
    group_dates_by_month,
    page_window,
    stakes_grade,
)


def test_stakes_grade_reads_both_official_spellings() -> None:
    assert stakes_grade("코리아컵(G1)") == "G1"
    assert stakes_grade("제13회 제주특별자치도지사배(Grade3)") == "G3"
    assert stakes_grade("제26회 농림축산식품부장관배(Grade2)") == "G2"
    assert stakes_grade("일반") is None
    assert stakes_grade(None) is None


def test_age_years_matches_completed_birthdays() -> None:
    birth = date(2023, 3, 22)

    assert age_years(birth, date(2026, 6, 14)) == 3
    assert age_years(birth, date(2026, 3, 21)) == 2
    assert age_years(birth, date(2026, 3, 22)) == 3
    assert age_years(None, date(2026, 8, 23)) is None
    assert format_age(birth, date(2026, 6, 14)) == "3세"
    assert format_age(None, date(2026, 8, 23)) == "—"


def test_finish_position_uses_special_labels() -> None:
    assert format_finish_position(1) == ("1위", 1, False)
    assert format_finish_position(94) == ("출전제외", 1094, True)
    assert format_finish_position(99) == ("경주취소", 1099, True)
    assert format_finish_position(94, scratched=True) == ("출전제외", 1094, True)
    assert format_finish_position(None, scratched=True) == ("취소", 2000, True)
    assert format_rating(0) == "—"
    assert format_rating(45) == "45"
    assert display_race_title("국6등급", "일반") == "국6등급"
    assert display_race_title("국6등급", "대통령배") == "대통령배"
    assert format_margin("½") == "½"
    assert format_margin(" - ") == "—"
    assert format_margin(None) == "—"


def test_triple_dividend_labels_match_stored_combination_shape() -> None:
    assert dividend_label("TRI") == "삼쌍승"
    assert dividend_label("TLA") == "삼복승"


def test_result_dividend_keys_follow_finish_order() -> None:
    from horse_racing.web.race_page import _result_dividend_keys

    finishes = [(9, 1), (2, 2), (4, 3), (11, 4)]
    assert _result_dividend_keys(finishes, starter_count=11) == [
        ("WIN", "9"),
        ("PLC", "9"),
        ("PLC", "2"),
        ("PLC", "4"),
        ("QNL", "2-9"),
        ("EXA", "9-2"),
        ("QPL", "2-9"),
        ("QPL", "4-9"),
        ("QPL", "2-4"),
        ("TLA", "2-4-9"),
        ("TRI", "9-2-4"),
    ]
    assert _result_dividend_keys([(1, 1)], starter_count=1) == [("WIN", "1")]
    assert _result_dividend_keys([(3, 1), (7, 1), (9, 3)], starter_count=8) == [
        ("WIN", "3"),
        ("WIN", "7"),
        ("PLC", "3"),
        ("PLC", "7"),
        ("PLC", "9"),
        ("QNL", "3-7"),
        ("EXA", "3-7"),
        ("EXA", "7-3"),
        ("QPL", "3-7"),
        ("QPL", "3-9"),
        ("QPL", "7-9"),
        ("TLA", "3-7-9"),
        ("TRI", "3-7-9"),
        ("TRI", "7-3-9"),
    ]


def test_forecast_runners_sort_by_predicted_rank_before_number() -> None:
    from horse_racing.web.insights import ForecastRunner, forecast_runner_sort_key

    def runner(number: int, rank: int | None, *, scratched: bool = False) -> ForecastRunner:
        return ForecastRunner(
            entry_id=number,
            horse_id=str(number),
            number=number,
            gate=None,
            horse="말",
            jockey="기수",
            weight="55kg",
            scratched=scratched,
            state="출전 예정",
            starts=0,
            wins=0,
            top3=0,
            win_rate="—",
            top3_rate="—",
            average_finish="—",
            same_distance="자료 없음",
            recent_finishes="—",
            recent_times=[],
            early_position=None,
            closing_time=None,
            style="자료 부족",
            style_reason="",
            predicted_rank=rank,
            prob_win="—",
            prob_top3="—",
        )

    ordered = sorted(
        [runner(1, 2), runner(2, 1), runner(3, None), runner(4, 1, scratched=True)],
        key=forecast_runner_sort_key,
    )
    assert [row.number for row in ordered] == [2, 1, 3, 4]


def test_date_and_page_helpers() -> None:
    dates = [date(2026, 8, 23), date(2026, 8, 22), date(2026, 7, 26)]
    groups = group_dates_by_month(dates)
    assert [label for label, _ in groups] == ["2026년 8월", "2026년 7월"]
    older, newer = adjacent_dates(dates, date(2026, 8, 22))
    assert older == date(2026, 7, 26)
    assert newer == date(2026, 8, 23)
    assert page_window(1, 1) == [1]
    assert page_window(5, 10) == [1, 0, 3, 4, 5, 6, 7, 0, 10]

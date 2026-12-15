from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import groupby

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from horse_racing.db.models import (
    OddsSnapshot,
    Race,
    Racecourse,
    RaceEntry,
    RaceResult,
    RunningTrial,
    RunningTrialResult,
)
from horse_racing.services.entry_sheet import MEET_METADATA
from horse_racing.web.entry_preview import EntryPreview, load_entry_previews
from horse_racing.web.formatting import (
    MAX_NORMAL_FINISH,
    display_race_title,
    format_age,
    format_clock,
    format_finish_position,
    format_margin,
    format_odds,
    format_race_time,
    format_rating,
    is_non_starter,
    now_seoul_ms,
    stakes_grade,
    today_seoul,
)
from horse_racing.web.insights import (
    format_trial_form_line,
    format_trial_form_token,
    format_win_pct,
    latest_win_probabilities,
    summarize_top3_field,
    win_probability_sort_key,
)
from horse_racing.web.race_scope import active_race_clause
from horse_racing.web.trial_page import trial_judgement, trial_other_counts

RACE_START_FOCUS_GRACE_MS = 60 * 1000
_RESULT_GRACE_MS = RACE_START_FOCUS_GRACE_MS


@dataclass(frozen=True, slots=True)
class RacecourseOption:
    meet_code: int
    name: str


@dataclass(frozen=True, slots=True)
class PosterHorse:
    number: int
    name: str
    jockey: str
    form: str
    scratched: bool
    entry_id: int
    win_pct: str | None = None
    win_label: str | None = None
    prediction_rank: int | None = None
    is_candidate: bool = False
    result_label: str = "—"
    result_time: str = "—"
    finish_sort: int = 999


@dataclass(frozen=True, slots=True)
class RaceRow:
    id: int
    href: str
    detail_href: str
    analysis_href: str
    course_name: str
    meet_code: int
    race_number: int
    start_time: str
    distance: str
    race_label: str
    condition_label: str
    entry_count: int
    runner_count: int
    status: str
    status_label: str
    winner: str
    winning_time: str
    posters: list[PosterHorse]
    scheduled_at_ms: int | None = None
    is_current: bool = False
    prediction_state: str | None = None
    candidate_count: int = 0
    prediction_count: int = 0
    stakes_grade: str | None = None
    awaiting_result: bool = False


@dataclass(frozen=True, slots=True)
class RaceGroup:
    course_name: str
    races: list[RaceRow]
    kind: str = "course"


@dataclass(frozen=True, slots=True)
class DayMeet:
    code: int | None
    label: str
    href: str
    selected: bool


@dataclass(frozen=True, slots=True)
class ScheduleDay:
    value: str
    href: str
    month_day: str
    weekday: str
    selected: bool
    has_race: bool
    has_trial: bool


@dataclass(frozen=True, slots=True)
class CalendarDateOption:
    value: str
    status: str
    has_race: bool
    has_trial: bool


@dataclass(frozen=True, slots=True)
class CalendarDay:
    day: date
    status: str
    has_race: bool
    has_trial: bool
    meet_codes: frozenset[int] = frozenset()


@dataclass(frozen=True, slots=True)
class CalendarIndex:
    days: tuple[CalendarDay, ...]


_TRIAL_JUDGEMENT_STRIP_CHARS = (
    "\t\n\v\f\r \x1c\x1d\x1e\x1f\x85\xa0\u1680"
    + "".join(chr(codepoint) for codepoint in range(0x2000, 0x200B))
    + "\u2028\u2029\u202f\u205f\u3000"
)


@dataclass(frozen=True, slots=True)
class TrialRow:
    id: int
    detail_href: str
    course_name: str
    race_number: int
    trial_round: str
    distance: str
    entry_count: int
    pass_count: int
    fail_count: int
    other_counts: dict[str, int]
    status_label: str


@dataclass(frozen=True, slots=True)
class EntryRow:
    horse_id: str
    horse_number: int
    horse_name: str
    horse_meta: str
    jockey_id: str | None
    jockey_name: str
    trainer_id: str | None
    trainer_name: str
    owner_id: str | None
    owner_name: str
    carried_weight: str
    body_weight: str
    weight_delta: int | None
    rating: str
    finish_position: str
    finish_sort: int
    special_outcome: bool
    scratched: bool
    row_class: str
    finish_time: str
    win_odds: str
    place_odds: str
    margin: str
    carried_weight_delta: float | None = None
    rest_weeks: str = "—"
    previous_race_date: str = ""
    equipment: str = "—"
    training_count: int | None = None
    prediction_rank: str = "—"
    place_probability: str = "—"
    recent_form: str = "—"


@dataclass(frozen=True, slots=True)
class RaceDetail:
    id: int
    course_name: str
    race_number: int
    date_label: str
    start_time: str
    distance: str
    grade: str
    race_name: str
    show_grade: bool
    weather_track: str
    status: str
    status_label: str
    detail_href: str
    entries: list[EntryRow]
    featured_entries: list[EntryRow]
    analysis_href: str = "/analysis"


@dataclass(frozen=True, slots=True)
class DashboardData:
    calendar_dates: list[CalendarDateOption]
    calendar_min_date: date | None
    calendar_max_date: date | None
    schedule_days: list[ScheduleDay]
    day_meets: list[DayMeet]
    prev_date: date | None
    next_date: date | None
    racecourses: list[RacecourseOption]
    selected_date: date | None
    selected_meet: int | None
    filter_query: str
    race_groups: list[RaceGroup]
    races: list[RaceRow]
    trials: list[TrialRow]
    selected_race: RaceDetail | None
    selected_trial_id: int | None
    race_count: int
    trial_count: int
    entry_count: int
    trial_entry_count: int
    completed_count: int
    scheduled_count: int
    meet_count: int
    race_follow: dict
    prev_date_href: str | None
    next_date_href: str | None
    selection_notice: str | None


def load_calendar_index(session: Session) -> CalendarIndex:
    """Load public date/status metadata for reuse across home and calendar requests."""
    status_rows = session.execute(
        select(Race.race_date_local, Race.status, Racecourse.kra_meet_code)
        .join(Racecourse)
        .where(active_race_clause())
        .distinct()
    )
    statuses: dict[date, set[str]] = defaultdict(set)
    meets: dict[date, set[int]] = defaultdict(set)
    for race_date, status, meet_code in status_rows:
        statuses[race_date].add(status)
        meets[race_date].add(meet_code)
    trial_dates: set[date] = set()
    for trial_date, meet_code in session.execute(
        select(RunningTrial.trial_date_local, RunningTrial.meet_code).distinct()
    ):
        trial_dates.add(trial_date)
        meets[trial_date].add(meet_code)
    return CalendarIndex(
        days=tuple(
            CalendarDay(
                day=day,
                status=_calendar_status(statuses.get(day, set())),
                has_race=day in statuses,
                has_trial=day in trial_dates,
                meet_codes=frozenset(meets[day]),
            )
            for day in sorted(meets, reverse=True)
        )
    )


def calendar_month_options(index: CalendarIndex, month: date) -> list[CalendarDateOption]:
    return [
        CalendarDateOption(
            value=item.day.isoformat(),
            status=item.status,
            has_race=item.has_race,
            has_trial=item.has_trial,
        )
        for item in index.days
        if item.day.year == month.year and item.day.month == month.month
    ]


def load_dashboard(
    session: Session,
    *,
    selected_date: date | None,
    selected_meet: int | None,
    selected_race_id: int | None,
    selected_trial_id: int | None = None,
    home_path: str = "/",
    mobile_view: bool = False,
    calendar_index: CalendarIndex | None = None,
) -> DashboardData:
    calendar_index = calendar_index or load_calendar_index(session)
    events_by_date = {item.day: item for item in calendar_index.days}
    available_dates = list(events_by_date)
    requested_meet = selected_meet
    if selected_date is None and selected_trial_id is not None:
        selected_date = session.scalar(
            select(RunningTrial.trial_date_local).where(RunningTrial.id == selected_trial_id)
        )
    elif selected_date is None and selected_race_id is not None:
        selected_date = session.scalar(
            select(Race.race_date_local).join(Racecourse)
            .where(Race.id == selected_race_id, active_race_clause())
        )
    if selected_date is None and available_dates:
        selected_date = _pick_live_date(available_dates, today_seoul())
    selected_meet = _meet_on_date(requested_meet, events_by_date.get(selected_date))
    older_date = newer_date = None
    if selected_date is not None:
        older_date = next((day for day in available_dates if day < selected_date), None)
        newer_date = next((day for day in reversed(available_dates) if day > selected_date), None)

    course_rows = session.execute(
        select(Racecourse.kra_meet_code, Racecourse.name_ko)
        .join(Race)
        .where(active_race_clause())
        .distinct()
        .order_by(Racecourse.kra_meet_code)
    ).all()
    racecourses = [RacecourseOption(meet_code=row[0], name=row[1]) for row in course_rows]

    statement = (
        select(Race)
        .join(Race.racecourse)
        .options(
            contains_eager(Race.racecourse),
            selectinload(Race.entries).joinedload(RaceEntry.horse),
            selectinload(Race.entries).joinedload(RaceEntry.jockey),
            selectinload(Race.entries).joinedload(RaceEntry.trainer),
            selectinload(Race.entries).joinedload(RaceEntry.owner),
            selectinload(Race.entries).joinedload(RaceEntry.result),
        )
        .where(active_race_clause())
    )
    if selected_date is not None:
        statement = statement.where(Race.race_date_local == selected_date)
    if selected_meet is None:
        statement = statement.order_by(
            Racecourse.kra_meet_code, Race.race_number, Race.scheduled_at_ms.asc().nulls_last()
        )
    else:
        statement = statement.where(Racecourse.kra_meet_code == selected_meet)
        statement = statement.order_by(Race.scheduled_at_ms.asc().nulls_last(), Race.race_number)
    races = list(session.scalars(statement).unique())

    trial_statement = select(RunningTrial).options(selectinload(RunningTrial.results))
    if selected_date is not None:
        trial_statement = trial_statement.where(RunningTrial.trial_date_local == selected_date)
    if selected_meet is not None:
        trial_statement = trial_statement.where(RunningTrial.meet_code == selected_meet)
    trial_statement = trial_statement.order_by(
        RunningTrial.meet_code, RunningTrial.trial_race_number
    )
    trials = list(session.scalars(trial_statement))

    chosen_race = next((race for race in races if race.id == selected_race_id), None)
    chosen_trial_id = next((trial.id for trial in trials if trial.id == selected_trial_id), None)
    selection_notice = None
    if selected_race_id is not None and (
        chosen_race is None or (requested_meet is not None and selected_meet != requested_meet)
    ):
        chosen_race = None
        selection_notice = (
            "선택한 날짜와 경마장에서 해당 경주를 찾을 수 없습니다. "
            "목록에서 경주를 선택해 주세요."
        )
    if selected_trial_id is not None and (
        chosen_trial_id is None or (requested_meet is not None and selected_meet != requested_meet)
    ):
        chosen_trial_id = None
        selection_notice = (
            "선택한 날짜와 경마장에서 해당 주행심사를 찾을 수 없습니다. "
            "목록에서 일정을 선택해 주세요."
        )
    if selected_trial_id is not None:
        chosen_race = None

    filter_query = _filter_query(selected_date, selected_meet)
    horse_ids = [entry.horse_id for race in races for entry in race.entries]
    form_by_horse = _recent_form_by_horse(session, horse_ids, selected_date)
    debut_ids = [horse_id for horse_id in horse_ids if horse_id not in form_by_horse]
    if debut_ids:
        form_by_horse.update(_recent_trial_form_by_horse(session, debut_ids, selected_date))
    win_probs = latest_win_probabilities(session, [race.id for race in races])
    race_rows = [
        _race_row(race, filter_query, form_by_horse, win_probs, home_path)
        for race in races
    ]
    if selected_meet is None:
        race_rows = [
            replace(
                row, detail_href=f"{row.detail_href}?from_meet=all",
                analysis_href=f"{row.analysis_href}?from_meet=all",
            )
            for row in race_rows
        ]
    now = now_seoul_ms()
    today = today_seoul()
    default_race_order = _order_mobile_races(
        race_rows,
        now_ms=now,
        selected_date=selected_date,
        today=today,
    )
    if mobile_view:
        race_rows = default_race_order
        race_groups = (
            [RaceGroup(course_name="", races=race_rows, kind="schedule")]
            if race_rows
            else []
        )
    else:
        race_rows = _sort_races_by_start(default_race_order)
        race_groups = _race_groups(race_rows, grouped=False)
    if selected_race_id is None and selected_trial_id is None and default_race_order:
        chosen_race = next(
            (race for race in races if race.id == default_race_order[0].id),
            chosen_race,
        )
    detail = _race_detail(session, chosen_race) if chosen_race is not None else None
    trial_rows = [_trial_row(trial) for trial in trials]
    if selected_meet is None:
        if detail is not None:
            detail = replace(detail, detail_href=f"{detail.detail_href}?from_meet=all")
        trial_rows = [
            replace(row, detail_href=f"{row.detail_href}?from_meet=all") for row in trial_rows
        ]
    entry_count = sum(len(race.entries) for race in races)
    trial_entry_count = sum(len(trial.results) for trial in trials)
    completed_count = sum(race.status == "completed" for race in races)
    scheduled_count = sum(race.status == "scheduled" for race in races)
    meet_count = len({race.racecourse_id for race in races})

    calendar_month = selected_date or (available_dates[0] if available_dates else None)
    return DashboardData(
        calendar_dates=(
            calendar_month_options(calendar_index, calendar_month)
            if calendar_month is not None else []
        ),
        calendar_min_date=available_dates[-1] if available_dates else None,
        calendar_max_date=available_dates[0] if available_dates else None,
        schedule_days=_schedule_days(selected_date, selected_meet, calendar_index, home_path),
        day_meets=_day_meets(session, selected_date, selected_meet, home_path),
        prev_date=older_date,
        next_date=newer_date,
        racecourses=racecourses,
        selected_date=selected_date,
        selected_meet=selected_meet,
        filter_query=filter_query,
        race_groups=race_groups,
        races=race_rows,
        trials=trial_rows,
        selected_race=detail,
        selected_trial_id=chosen_trial_id,
        race_count=len(races),
        trial_count=len(trials),
        entry_count=entry_count,
        trial_entry_count=trial_entry_count,
        completed_count=completed_count,
        scheduled_count=scheduled_count,
        meet_count=meet_count,
        race_follow={
            "date": selected_date.isoformat() if selected_date else None,
            "today": today.isoformat(),
            "serverNow": now,
            "graceMs": RACE_START_FOCUS_GRACE_MS,
            "meet": selected_meet,
            "races": [
                {"id": row.id, "start": row.scheduled_at_ms, "status": row.status}
                for row in _sort_races_by_start(race_rows)
            ],
        },
        prev_date_href=(
            _date_href(home_path, older_date, selected_meet, events_by_date.get(older_date))
            if older_date else None
        ),
        next_date_href=(
            _date_href(home_path, newer_date, selected_meet, events_by_date.get(newer_date))
            if newer_date else None
        ),
        selection_notice=selection_notice,
    )


_WEEKDAYS = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")
_MEET_SHORT = {1: "서울", 2: "제주", 3: "부경", 4: "영천"}


def _meet_on_date(meet: int | None, event: CalendarDay | None) -> int | None:
    return None if event and event.meet_codes and meet not in event.meet_codes else meet


def _date_href(path: str, day: date, meet: int | None, event: CalendarDay | None) -> str:
    return f"{path}?{_filter_query(day, _meet_on_date(meet, event))}"


def _schedule_days(
    selected_date: date | None,
    selected_meet: int | None,
    calendar_index: CalendarIndex,
    home_path: str = "/",
) -> list[ScheduleDay]:
    anchor = selected_date or today_seoul()
    monday = anchor - timedelta(days=anchor.weekday())
    last_offset = min(6, (date.max - monday).days)
    sunday = monday + timedelta(days=last_offset)
    event_days = {item.day: item for item in calendar_index.days if monday <= item.day <= sunday}
    days: list[ScheduleDay] = []
    for offset, weekday_name in enumerate(_WEEKDAYS[:last_offset + 1]):
        day = monday + timedelta(days=offset)
        event = event_days.get(day)
        days.append(
            ScheduleDay(
                value=day.isoformat(),
                href=_date_href(home_path, day, selected_meet, event),
                month_day=f"{day.month}월 {day.day}일",
                weekday=weekday_name,
                selected=selected_date == day,
                has_race=bool(event and event.has_race),
                has_trial=bool(event and event.has_trial),
            )
        )
    return days


def _day_meets(
    session: Session,
    selected_date: date | None,
    selected_meet: int | None,
    home_path: str = "/",
) -> list[DayMeet]:
    if selected_date is None:
        return []
    date_query = f"date={selected_date.isoformat()}"
    race_rows = session.execute(
        select(Racecourse.kra_meet_code, Racecourse.name_ko)
        .join(Race, Race.racecourse_id == Racecourse.id)
        .where(active_race_clause(), Race.race_date_local == selected_date)
        .distinct()
        .order_by(Racecourse.kra_meet_code)
    ).all()
    labels = {row[0]: row[1] for row in race_rows}
    for code in session.scalars(
        select(RunningTrial.meet_code)
        .where(RunningTrial.trial_date_local == selected_date)
        .distinct()
    ):
        labels.setdefault(code, MEET_METADATA.get(code, (str(code), str(code)))[1])
    ordered = sorted(labels.items())
    meets: list[DayMeet] = []
    if len(ordered) > 1:
        meets.append(
            DayMeet(
                code=None,
                label="전체",
                href=f"{home_path}?{date_query}",
                selected=selected_meet is None,
            )
        )
    for code, name in ordered:
        meets.append(
            DayMeet(
                code=code,
                label=_MEET_SHORT.get(code, name),
                href=f"{home_path}?{date_query}&meet={code}",
                selected=selected_meet == code or (selected_meet is None and len(ordered) == 1),
            )
        )
    return meets


def _calendar_status(statuses: set[str]) -> str:
    if not statuses:
        return "trial-only"
    if statuses == {"completed"}:
        return "completed"
    if statuses == {"scheduled"}:
        return "scheduled"
    return "mixed"


def _trial_row(trial: RunningTrial) -> TrialRow:
    return TrialRow(
        id=trial.id,
        detail_href=f"/running-trials/{trial.id}",
        course_name=MEET_METADATA[trial.meet_code][1],
        race_number=trial.trial_race_number,
        trial_round=f"제{trial.trial_round}회" if trial.trial_round is not None else "회차 미상",
        distance=f"{trial.distance_m:,}m",
        entry_count=len(trial.results),
        pass_count=sum(trial_judgement(row.judgement) == "합격" for row in trial.results),
        fail_count=sum(trial_judgement(row.judgement) == "불합격" for row in trial.results),
        other_counts=trial_other_counts(trial),
        status_label="심사 완료",
    )


def _filter_query(selected_date: date | None, selected_meet: int | None) -> str:
    parts: list[str] = []
    if selected_date is not None:
        parts.append(f"date={selected_date.isoformat()}")
    if selected_meet is not None:
        parts.append(f"meet={selected_meet}")
    return "&".join(parts)


def _race_groups(rows: list[RaceRow], *, grouped: bool) -> list[RaceGroup]:
    if not grouped:
        return [RaceGroup(course_name="", races=rows)] if rows else []
    groups: list[RaceGroup] = []
    for course_name, items in groupby(rows, key=lambda row: row.course_name):
        groups.append(RaceGroup(course_name=course_name, races=list(items)))
    return groups


def _pick_live_date(available_dates: list[date], today: date) -> date:
    if today in available_dates:
        return today
    return min(available_dates, key=lambda item: (abs((item - today).days), item < today))


def _sort_races_by_start(rows: list[RaceRow]) -> list[RaceRow]:
    return sorted(
        rows,
        key=lambda row: (
            row.scheduled_at_ms is None,
            row.scheduled_at_ms or 0,
            row.race_number,
            row.meet_code,
            row.id,
        ),
    )


def _current_race_index(rows: list[RaceRow], now_ms: int) -> int | None:
    """Focus the next scheduled time window, keeping the last race after the card."""
    timed = [
        (index, row.scheduled_at_ms)
        for index, row in enumerate(rows)
        if row.scheduled_at_ms is not None and row.status != "cancelled"
    ]
    if not timed:
        return None
    in_focus_window = [
        index
        for index, scheduled_at in timed
        if scheduled_at + RACE_START_FOCUS_GRACE_MS > now_ms
    ]
    if in_focus_window:
        return in_focus_window[0]
    return timed[-1][0]


def _order_mobile_races(
    rows: list[RaceRow],
    *,
    now_ms: int,
    selected_date: date | None,
    today: date,
) -> list[RaceRow]:
    ordered = _sort_races_by_start(rows)
    if not ordered:
        return ordered
    live = selected_date == today and any(row.scheduled_at_ms is not None for row in ordered)
    index = _current_race_index(ordered, now_ms) if live else None
    rotated = ordered[index:] + ordered[:index] if index is not None and index > 0 else ordered
    current_id = ordered[index].id if index is not None else None
    return [
        replace(
            row,
            is_current=row.id == current_id,
            awaiting_result=(
                row.status == "scheduled"
                and row.scheduled_at_ms is not None
                and row.scheduled_at_ms + _RESULT_GRACE_MS <= now_ms
            ),
        )
        for row in rotated
    ]


def load_race_follow_schedule(session: Session, day: date, meet: int | None) -> list[dict]:
    """Small schedule-only read; no runner/result/forecast queries for the timer."""
    statement = (
        select(Race.id, Race.scheduled_at_ms, Race.status)
        .join(Race.racecourse)
        .where(active_race_clause(), Race.race_date_local == day)
        .order_by(Race.scheduled_at_ms.asc().nulls_last(), Race.race_number,
                  Racecourse.kra_meet_code, Race.id)
        .limit(100)
    )
    if meet is not None:
        statement = statement.where(Racecourse.kra_meet_code == meet)
    return [
        {"id": row.id, "start": row.scheduled_at_ms, "status": row.status}
        for row in session.execute(statement)
    ]


def _recent_form_by_horse(
    session: Session,
    horse_ids: list[int],
    before: date | None,
) -> dict[int, str]:
    if not horse_ids or before is None:
        return {}
    ranked = (
        select(
            RaceEntry.horse_id.label("horse_id"),
            Race.race_date_local.label("race_date"),
            Race.id.label("race_id"),
            RaceResult.finish_position.label("position"),
            RaceResult.disqualified.label("disqualified"),
            func.row_number().over(
                partition_by=RaceEntry.horse_id,
                order_by=(Race.race_date_local.desc(), Race.id.desc()),
            ).label("recency"),
        )
        .join(Race, Race.id == RaceEntry.race_id)
        .join(RaceResult, RaceResult.race_entry_id == RaceEntry.id)
        .where(
            RaceEntry.horse_id.in_(horse_ids),
            Race.race_date_local < before,
            RaceResult.finish_position.is_not(None),
        )
    ).subquery()
    rows = session.execute(
        select(
            ranked.c.horse_id,
            ranked.c.race_date,
            ranked.c.race_id,
            ranked.c.position,
            ranked.c.disqualified,
        )
        .where(ranked.c.recency <= 5)
        .order_by(ranked.c.horse_id, ranked.c.recency)
    ).all()
    form: dict[int, list[str]] = defaultdict(list)
    for horse_id, _race_date, _race_id, position, disqualified in rows:
        if disqualified or position >= 90:
            form[horse_id].append("-")
        else:
            form[horse_id].append(str(position))
    return {
        horse_id: "-".join(finishes) if finishes else "—"
        for horse_id, finishes in form.items()
    }


def _recent_trial_form_by_horse(
    session: Session,
    horse_ids: list[int],
    before: date | None,
) -> dict[int, str]:
    if not horse_ids or before is None:
        return {}
    raw_judgement = func.coalesce(RunningTrialResult.judgement, "")
    judgement = func.ltrim(
        func.rtrim(raw_judgement, _TRIAL_JUDGEMENT_STRIP_CHARS),
        _TRIAL_JUDGEMENT_STRIP_CHARS,
    )
    ranked = (
        select(
            RunningTrialResult.horse_id.label("horse_id"),
            RunningTrial.trial_date_local.label("trial_date"),
            RunningTrial.id.label("trial_id"),
            RunningTrialResult.finish_position.label("position"),
            RunningTrialResult.judgement.label("judgement"),
            func.row_number().over(
                partition_by=RunningTrialResult.horse_id,
                order_by=(RunningTrial.trial_date_local.desc(), RunningTrial.id.desc()),
            ).label("recency"),
        )
        .join(RunningTrial, RunningTrial.id == RunningTrialResult.running_trial_id)
        .where(
            RunningTrialResult.horse_id.in_(horse_ids),
            RunningTrial.trial_date_local < before,
            ~judgement.in_(("출", "심", "주")),
            or_(
                RunningTrialResult.finish_position.between(1, MAX_NORMAL_FINISH),
                judgement.in_(("합", "불", "연", "유")),
            ),
        )
    ).subquery()
    rows = session.execute(
        select(
            ranked.c.horse_id,
            ranked.c.trial_date,
            ranked.c.trial_id,
            ranked.c.position,
            ranked.c.judgement,
        )
        .where(ranked.c.recency <= 5)
        .order_by(ranked.c.horse_id, ranked.c.recency)
    ).all()
    form: dict[int, list[str]] = defaultdict(list)
    for horse_id, _trial_date, _trial_id, position, judgement in rows:
        token = format_trial_form_token(position, judgement)
        if token:
            form[horse_id].append(token)
    return {
        horse_id: format_trial_form_line(tokens)
        for horse_id, tokens in form.items()
        if tokens
    }


def _entry_finish(entry: RaceEntry, *, show_code: bool = True) -> tuple[str, int, bool]:
    result = entry.result
    return format_finish_position(
        result.finish_position if result else None,
        scratched=entry.scratched,
        disqualified=result.disqualified if result else False,
        rank_remark=result.rank_remark if result else None,
        margin_text=result.margin_text if result else None,
        show_code=show_code,
    )


def _race_row(
    race: Race,
    filter_query: str,
    form_by_horse: dict[int, str],
    win_probs: dict[int, float],
    home_path: str,
) -> RaceRow:
    winner_entry = next(
        (
            entry
            for entry in race.entries
            if entry.result is not None and entry.result.finish_position == 1
        ),
        None,
    )
    winner = winner_entry.horse.name_ko if winner_entry is not None else "—"
    winning_time = (
        format_race_time(winner_entry.result.finish_time_ms)
        if winner_entry is not None and winner_entry.result is not None
        else "—"
    )
    status, status_label = race_status(race.status)
    query = f"{filter_query}&race_id={race.id}" if filter_query else f"race_id={race.id}"
    has_field_predictions = any(entry.id in win_probs for entry in race.entries)
    finishes = {entry.id: _entry_finish(entry) for entry in race.entries}
    non_starters = {
        entry.id for entry in race.entries
        if is_non_starter(finishes[entry.id][0], scratched=entry.scratched)
    }
    top3_summary = summarize_top3_field(
        [
            (entry.id, win_probs.get(entry.id), entry.id in non_starters)
            for entry in race.entries
        ]
    )
    def poster_sort_key(entry: RaceEntry):
        if race.status == "completed":
            _, finish_sort, _ = finishes[entry.id]
            return finish_sort, entry.horse_number or 999
        return win_probability_sort_key(
            scratched=entry.id in non_starters,
            number=entry.horse_number,
            win_prob=win_probs.get(entry.id),
            has_field_predictions=has_field_predictions,
        )

    posters = [
        PosterHorse(
            number=entry.horse_number or 0,
            name=entry.horse.name_ko,
            jockey=entry.jockey.name_ko if entry.jockey else "미정",
            form=form_by_horse.get(entry.horse_id, "—"),
            scratched=entry.id in non_starters,
            entry_id=entry.id,
            win_pct=None if entry.id in non_starters else format_win_pct(win_probs.get(entry.id)),
            win_label=top3_summary.labels.get(entry.id),
            prediction_rank=top3_summary.ranks.get(entry.id),
            is_candidate=(
                top3_summary.ranks.get(entry.id) is not None
                and top3_summary.ranks[entry.id] <= top3_summary.candidate_count
            ),
            result_label=finishes[entry.id][0],
            result_time=format_race_time(
                entry.result.finish_time_ms if entry.result is not None else None
            ),
            finish_sort=finishes[entry.id][1],
        )
        for entry in sorted(race.entries, key=poster_sort_key)
    ]
    meet_code = race.racecourse.kra_meet_code
    return RaceRow(
        id=race.id,
        href=f"{home_path}?{query}",
        detail_href=f"/races/{race.id}",
        analysis_href=f"/races/{race.id}",
        course_name=race.racecourse.name_ko,
        meet_code=meet_code,
        race_number=race.race_number,
        start_time=format_clock(race.scheduled_at_ms),
        distance=f"{race.distance_m:,}m",
        race_label=display_race_title(race.grade, race.race_name),
        condition_label=(race.grade or "").strip() or "등급 미제공",
        entry_count=len(race.entries),
        runner_count=len(race.entries) - len(non_starters),
        status=status,
        status_label=status_label,
        winner=winner,
        winning_time=winning_time,
        posters=posters,
        scheduled_at_ms=race.scheduled_at_ms,
        prediction_state=top3_summary.race_state,
        candidate_count=top3_summary.candidate_count,
        prediction_count=top3_summary.prediction_count,
        stakes_grade=stakes_grade(race.race_name),
    )


def _race_detail(session: Session, race: Race) -> RaceDetail:
    odds = {
        (snapshot.bet_type, snapshot.selection_key): snapshot.odds
        for snapshot in session.scalars(
            select(OddsSnapshot).where(
                OddsSnapshot.race_id == race.id,
                OddsSnapshot.bet_type.in_(("WIN", "PLC")),
            )
        )
    }
    previews = load_entry_previews(session, race)
    horse_ids = [entry.horse_id for entry in race.entries]
    form_by_horse = _recent_form_by_horse(session, horse_ids, race.race_date_local)
    debut_ids = [horse_id for horse_id in horse_ids if horse_id not in form_by_horse]
    if debut_ids:
        form_by_horse.update(_recent_trial_form_by_horse(session, debut_ids, race.race_date_local))
    win_probs = latest_win_probabilities(session, [race.id])
    non_starters = {
        entry.id for entry in race.entries
        if is_non_starter(_entry_finish(entry)[0], scratched=entry.scratched)
    }
    top3_summary = summarize_top3_field(
        [(entry.id, win_probs.get(entry.id), entry.id in non_starters) for entry in race.entries]
    )
    entries = [
        _entry_row(
            entry,
            odds,
            previews.get(entry.horse_id),
            prediction_rank=top3_summary.ranks.get(entry.id),
            place_probability=(
                None if entry.id in non_starters else format_win_pct(win_probs.get(entry.id))
            ),
            recent_form=form_by_horse.get(entry.horse_id),
        )
        for entry in race.entries
    ]
    entries.sort(key=lambda entry: (entry.finish_sort, entry.horse_number))
    featured_entries = []
    if race.status == "completed":
        featured_entries = [entry for entry in entries if 1 <= entry.finish_sort <= 3]
    elif race.status == "scheduled":
        featured_entries = sorted(
            (
                entry
                for entry in entries
                if entry.prediction_rank.isdecimal() and not entry.scratched
            ),
            key=lambda entry: int(entry.prediction_rank),
        )[:3]
    condition_parts = [part for part in (race.weather, race.track_condition) if part]
    if race.track_moisture_percent is not None:
        condition_parts.append(f"함수율 {race.track_moisture_percent:g}%")
    status, status_label = race_status(race.status, race.scheduled_at_ms)
    title = display_race_title(race.grade, race.race_name)
    grade = race.grade or "등급 정보 없음"
    return RaceDetail(
        id=race.id,
        course_name=race.racecourse.name_ko,
        race_number=race.race_number,
        date_label=race.race_date_local.strftime("%Y.%m.%d"),
        start_time=format_clock(race.scheduled_at_ms),
        distance=f"{race.distance_m:,}m",
        grade=grade,
        race_name=title,
        show_grade=bool(race.grade) and grade != title,
        weather_track=" · ".join(condition_parts) or "주로 정보 없음",
        status=status,
        status_label=status_label,
        detail_href=f"/races/{race.id}",
        entries=entries,
        featured_entries=featured_entries,
        analysis_href=(
            f"/analysis?date={race.race_date_local.isoformat()}"
            f"&meet={race.racecourse.kra_meet_code}&race_id={race.id}&tab=forecast"
        ),
    )


def _entry_row(
    entry: RaceEntry,
    odds: dict[tuple[str, str], float],
    preview: EntryPreview | None = None,
    *,
    prediction_rank: int | None = None,
    place_probability: str | None = None,
    recent_form: str | None = None,
) -> EntryRow:
    result = entry.result
    label, sort_key, special = _entry_finish(entry)
    horse_meta = " · ".join(
        part
        for part in (
            format_age(entry.horse.birth_date, entry.race.race_date_local),
            entry.horse.origin_country,
            entry.horse.sex,
        )
        if part and part != "—"
    )
    body_weight = "—"
    if entry.body_weight_kg is not None:
        change = entry.body_weight_change_kg
        change_label = f" ({change:+d})" if change is not None else ""
        body_weight = f"{entry.body_weight_kg}kg{change_label}"
    classes = []
    if special or entry.scratched:
        classes.append("non-finisher")
    elif 1 <= sort_key <= 3:
        classes.append("placed")
        classes.append(f"placed-{sort_key}")
    selection_key = str(entry.horse_number)
    carried_weight = (
        f"{entry.carried_weight_kg:g}kg" if entry.carried_weight_kg is not None else "—"
    )
    if preview is not None and preview.weight_delta is not None:
        change_label = f"{preview.weight_delta:+g}" if preview.weight_delta else "0"
        carried_weight += f" ({change_label})"
    rest_weeks = "—"
    if preview is not None and preview.previous_date is not None:
        days = (entry.race.race_date_local - preview.previous_date).days
        rest_weeks = f"{round(days / 7)}주"
    return EntryRow(
        horse_id=entry.horse.kra_horse_id,
        horse_number=entry.horse_number,
        horse_name=entry.horse.name_ko,
        horse_meta=horse_meta or "정보 없음",
        jockey_id=entry.jockey.kra_jockey_id if entry.jockey else None,
        jockey_name=entry.jockey.name_ko if entry.jockey else "—",
        trainer_id=entry.trainer.kra_trainer_id if entry.trainer else None,
        trainer_name=entry.trainer.name_ko if entry.trainer else "—",
        owner_id=entry.owner.kra_owner_id if entry.owner else None,
        owner_name=entry.owner.name_ko if entry.owner else "—",
        carried_weight=carried_weight,
        body_weight=body_weight,
        weight_delta=entry.body_weight_change_kg,
        rating=format_rating(entry.rating),
        finish_position=label,
        finish_sort=sort_key,
        special_outcome=special,
        scratched=is_non_starter(label, scratched=entry.scratched),
        row_class=" ".join(classes),
        finish_time=format_race_time(result.finish_time_ms if result else None),
        win_odds=format_odds(odds.get(("WIN", selection_key))),
        place_odds=format_odds(odds.get(("PLC", selection_key))),
        margin=format_margin(result.margin_text if result else None),
        carried_weight_delta=preview.weight_delta if preview else None,
        rest_weeks=rest_weeks,
        previous_race_date=preview.previous_date.isoformat()
        if preview and preview.previous_date else "",
        equipment=preview.equipment if preview else "—",
        training_count=preview.training_count if preview else None,
        prediction_rank=str(prediction_rank) if prediction_rank else "—",
        place_probability=place_probability or "—",
        recent_form=recent_form or "—",
    )


def race_status(status: str, scheduled_at_ms: int | None = None) -> tuple[str, str]:
    if status == "completed":
        return "completed", "종료"
    if status == "cancelled":
        return "cancelled", "취소"
    if scheduled_at_ms is not None and scheduled_at_ms + _RESULT_GRACE_MS <= now_seoul_ms():
        return "scheduled", "결과 대기"
    return "scheduled", "예정"

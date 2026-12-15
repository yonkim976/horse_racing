"""Data for the public home page."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from horse_racing.db.models import (
    Horse,
    ModelPrediction,
    PredictionRun,
    Race,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.web.dashboard import RACE_START_FOCUS_GRACE_MS
from horse_racing.web.formatting import SEOUL, format_clock, format_race_time, stakes_grade
from horse_racing.web.race_articles import load_home_article_cards, load_race_article_slugs
from horse_racing.web.race_scope import active_race_clause

_WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")
_RACE_EDITION = re.compile(r"^제\s*\d+\s*회\s*")
_RACE_GRADE_SUFFIX = re.compile(r"\s*\((?:G|Grade)\s*[123]\)\s*$", re.IGNORECASE)
_ENTRY_UPDATE_OVERRIDES = {date(2026, 12, 9): time(17)}
_WINNER_FILTERS = (
    RaceEntry.scratched.is_(False),
    RaceResult.finish_position == 1,
    RaceResult.disqualified.is_(False),
)


def pending_entry_update_at(now_ms: int) -> datetime | None:
    now = datetime.fromtimestamp(now_ms / 1000, tz=SEOUL)
    days_until_wednesday = 2 - now.weekday()
    if days_until_wednesday < 0:
        return None
    wednesday = now.date() + timedelta(days=days_until_wednesday)
    update_time = _ENTRY_UPDATE_OVERRIDES.get(wednesday, time(19))
    update_at = datetime.combine(wednesday, update_time, tzinfo=SEOUL)
    return update_at if now < update_at else None


@dataclass(frozen=True)
class HomeRace:
    course: str
    number: int
    start_time: str
    distance: str
    grade: str
    field_size: int | None
    prediction_href: str


@dataclass(frozen=True)
class HomePreviewLeader:
    number: int
    name: str
    percent: float
    horse_id: str


@dataclass(frozen=True)
class HomePreview:
    race: HomeRace
    article: dict | None
    leaders: list[HomePreviewLeader]
    meet: int


@dataclass(frozen=True)
class HomeData:
    races: list[HomeRace]
    race_date: date | None
    date_label: str
    race_is_today: bool
    prediction_published: bool
    featured_article: dict | None
    next_change_ms: int | None
    highlights: list["HomeHighlight"]
    highlight_date: date | None
    highlight_is_today: bool
    has_entries: bool
    awaiting_results: bool
    previews: list[HomePreview] = field(default_factory=list)


@dataclass(frozen=True)
class HomeHighlight:
    race: HomeRace
    stakes_name: str
    article: dict | None


@dataclass(frozen=True)
class HomeRaceWinner:
    number: int
    name: str
    time: str | None


@dataclass(frozen=True)
class HomeRecentRace:
    date: date
    course: str
    number: int
    title: str
    distance: str
    winners: list[HomeRaceWinner]
    result_href: str
    article_href: str | None


def _stakes_name(race_name: str | None) -> str:
    if not race_name or not stakes_grade(race_name):
        return ""
    return _RACE_EDITION.sub("", _RACE_GRADE_SUFFIX.sub("", race_name)).strip()


def _home_race(row: Row) -> HomeRace:
    return HomeRace(
        course="부산" if row.kra_meet_code == 3 else row.name_ko,
        number=row.race_number,
        start_time=format_clock(row.scheduled_at_ms),
        distance=f"{row.distance_m:,}m",
        grade=(row.grade or "").strip(),
        field_size=row.field_size,
        prediction_href="/analysis?" + urlencode({
            "date": row.race_date_local.isoformat(), "meet": row.kra_meet_code,
            "race_id": row.id, "tab": "forecast",
        }),
    )


def _race_key(row: Row) -> tuple[date, int, int]:
    return row.race_date_local, row.kra_meet_code, row.race_number


def _completed_race_rows():
    return (
        select(
            Race.id, Race.race_date_local, Race.race_number, Race.distance_m,
            Race.race_name, Racecourse.name_ko, Racecourse.kra_meet_code,
        )
        .join(Race.racecourse)
        .where(Race.status == "completed", active_race_clause())
    )


def _load_winners(session: Session, race_ids: list[int]) -> dict[int, list[HomeRaceWinner]]:
    rows = session.execute(
        select(RaceEntry.race_id, RaceEntry.horse_number, Horse.name_ko, RaceResult.finish_time_ms)
        .select_from(RaceEntry)
        .join(RaceEntry.horse)
        .join(RaceEntry.result)
        .where(RaceEntry.race_id.in_(race_ids), *_WINNER_FILTERS)
        .order_by(RaceEntry.race_id, RaceEntry.horse_number)
    )
    winners: dict[int, list[HomeRaceWinner]] = defaultdict(list)
    for race_id, number, name, time_ms in rows:
        winners[race_id].append(
            HomeRaceWinner(number, name, format_race_time(time_ms) if time_ms else None),
        )
    return winners


def _home_recent_race(
    race: Row, winners: list[HomeRaceWinner], article_slug: str | None,
) -> HomeRecentRace:
    course = "부산" if race.kra_meet_code == 3 else race.name_ko
    return HomeRecentRace(
        date=race.race_date_local,
        course=course,
        number=race.race_number,
        title=_stakes_name(race.race_name) or f"{course} {race.race_number}경주",
        distance=f"{race.distance_m:,}m",
        winners=winners,
        result_href=f"/races/{race.id}",
        article_href=f"/articles/{article_slug}" if article_slug else None,
    )


def load_home_recent_race(session: Session, *, today: date) -> HomeRecentRace | None:
    last_day = (
        select(Race.race_date_local)
        .join(Race.racecourse)
        .where(Race.race_date_local < today, Race.status == "completed", active_race_clause())
        .order_by(Race.race_date_local.desc())
        .limit(1)
        .correlate(None)
        .scalar_subquery()
    )
    rows = session.execute(
        _completed_race_rows()
        .where(Race.race_date_local == last_day)
        .order_by(Race.scheduled_at_ms.desc().nulls_last(), Race.id)
    ).all()
    if not rows:
        return None

    article_slugs = load_race_article_slugs(session, {rows[0].race_date_local})
    race = min(rows, key=lambda row: (
        _race_key(row) not in article_slugs, stakes_grade(row.race_name) or "G4",
    ))
    winners = _load_winners(session, [race.id])
    return _home_recent_race(race, winners.get(race.id, []), article_slugs.get(_race_key(race)))


def load_home_results(session: Session, *, today: date) -> list[HomeRecentRace]:
    has_winner = (
        select(RaceEntry.id)
        .join(RaceEntry.result)
        .where(RaceEntry.race_id == Race.id, *_WINNER_FILTERS)
        .exists()
    )
    rows = session.execute(
        _completed_race_rows()
        .where(Race.race_date_local <= today, has_winner)
        .order_by(
            Race.race_date_local.desc(),
            func.coalesce(Race.actual_start_at_ms, Race.scheduled_at_ms).desc().nulls_last(),
            Race.race_number.desc(), Race.id,
        )
        .limit(5)
    ).all()
    if not rows:
        return []

    latest_date = rows[0].race_date_local
    races = [row for row in rows if row.race_date_local == latest_date]
    winners = _load_winners(session, [race.id for race in races])
    article_slugs = load_race_article_slugs(session, {latest_date})
    return [
        _home_recent_race(race, winners[race.id], article_slugs.get(_race_key(race)))
        for race in races if race.id in winners
    ]


def _load_preview_predictions(
    session: Session, race_ids: list[int], now_ms: int,
) -> tuple[set[int], dict[int, list[HomePreviewLeader]]]:
    if not race_ids:
        return set(), {}
    rows = session.execute(
        select(
            ModelPrediction.race_id, PredictionRun.id.label("run_id"),
            PredictionRun.publication_mode, PredictionRun.published_at_ms,
            RaceEntry.horse_number, Horse.name_ko, Horse.kra_horse_id,
            RaceEntry.scratched, ModelPrediction.prob_win,
        )
        .join(ModelPrediction.prediction_run)
        .join(RaceEntry, RaceEntry.id == ModelPrediction.race_entry_id)
        .join(RaceEntry.horse)
        .where(
            ModelPrediction.race_id.in_(race_ids),
            RaceEntry.race_id == ModelPrediction.race_id,
            PredictionRun.publication_mode.in_(("live", "historical")),
        )
        .order_by(
            PredictionRun.published_at_ms.desc(), PredictionRun.id.desc(),
            ModelPrediction.prob_win.desc(), RaceEntry.horse_number,
        )
    )
    published_races: set[int] = set()
    chosen_run: dict[int, int] = {}
    leaders: dict[int, list[HomePreviewLeader]] = defaultdict(list)
    for row in rows:
        published_races.add(row.race_id)
        if row.publication_mode != "live" or row.published_at_ms > now_ms:
            continue
        # Pick the run before excluding scratches so a newer run cannot expose older runners.
        if row.run_id != chosen_run.setdefault(row.race_id, row.run_id) or row.scratched:
            continue
        race_leaders = leaders[row.race_id]
        if len(race_leaders) < 3:
            race_leaders.append(HomePreviewLeader(
                row.horse_number, row.name_ko, round(row.prob_win * 100, 1), row.kra_horse_id,
            ))
    return published_races, leaders


def _highlight_races(
    rows: list[Row], article_slugs: dict[tuple[date, int, int], str], upcoming_ids: set[int],
) -> list[Row]:
    major = sorted(
        (row for row in rows if stakes_grade(row.race_name)),
        key=lambda row: stakes_grade(row.race_name),
    )[:2]
    major_ids = {row.id for row in major}
    # Keep major races in chronological order. Use the remaining space for other tracks.
    selected = [row for row in rows if row.id in major_ids]
    meets = {row.kra_meet_code for row in selected}
    remaining = sorted(
        (row for row in rows if row.id not in major_ids),
        key=lambda row: (_race_key(row) not in article_slugs, row.id not in upcoming_ids),
    )
    for row in remaining:
        if row.kra_meet_code not in meets and len(selected) < 3:
            selected.append(row)
            meets.add(row.kra_meet_code)
    picked_ids = {row.id for row in selected}
    selected.extend(row for row in remaining if row.id not in picked_ids)
    return selected[:3]


def load_home_data(session: Session, *, today: date, now_ms: int) -> HomeData:
    upcoming = (
        active_race_clause(),
        Race.status == "scheduled",
        or_(
            Race.scheduled_at_ms.is_(None),
            Race.scheduled_at_ms > now_ms - RACE_START_FOCUS_GRACE_MS,
        ),
    )
    next_day = (
        select(Race.race_date_local)
        .join(Race.racecourse)
        .where(Race.race_date_local >= today, *upcoming)
        .order_by(Race.race_date_local)
        .limit(1)
        .correlate(None)
        .scalar_subquery()
    )
    rows = session.execute(
        select(
            Race.id, Race.race_date_local, Race.race_number, Race.scheduled_at_ms,
            Race.distance_m, Race.grade, Race.field_size, Race.race_name, Race.status,
            Racecourse.name_ko, Racecourse.kra_meet_code,
            Race.entries.any(RaceEntry.scratched.is_(False)).label("has_entries"),
        )
        .join(Race.racecourse)
        .where(
            or_(Race.race_date_local == today, Race.race_date_local == next_day),
            active_race_clause(), Race.status != "cancelled",
        )
        .order_by(
            Race.race_date_local, Race.scheduled_at_ms.asc().nulls_last(),
            Racecourse.kra_meet_code, Race.race_number,
        )
    ).all()
    upcoming_rows = [
        row for row in rows if row.status == "scheduled" and (
            row.scheduled_at_ms is None
            or row.scheduled_at_ms > now_ms - RACE_START_FOCUS_GRACE_MS
        )
    ]
    featured = upcoming_rows[0] if upcoming_rows else None
    day = featured.race_date_local if featured else None
    upcoming_races = [(row, _home_race(row)) for row in upcoming_rows if row.race_date_local == day]
    preview_races = upcoming_races[:5]
    highlight_date = today if any(row.race_date_local == today for row in rows) else day
    dates = {value for value in (day, highlight_date) if value is not None}
    article_slugs = load_race_article_slugs(session, dates) if dates else {}
    highlight_rows = _highlight_races(
        [row for row in rows if row.race_date_local == highlight_date
         and (featured is None or row.id != featured.id)],
        article_slugs,
        {row.id for row in upcoming_rows},
    )
    visible_rows = [*(row for row, _ in preview_races), *highlight_rows]
    visible_slugs = {
        article_slugs[key] for row in visible_rows if (key := _race_key(row)) in article_slugs
    }
    cards = load_home_article_cards(session, visible_slugs)
    published_races, leaders = _load_preview_predictions(
        session, [row.id for row, _ in preview_races], now_ms,
    )
    previews = [
        HomePreview(
            race=race,
            article=cards.get(article_slugs.get(_race_key(row))),
            leaders=leaders.get(row.id, []),
            meet=row.kra_meet_code,
        )
        for row, race in preview_races
    ]
    highlights = [
        HomeHighlight(
            race=_home_race(row),
            stakes_name=_stakes_name(row.race_name),
            article=cards.get(article_slugs.get(_race_key(row))),
        )
        for row in highlight_rows
    ]
    return HomeData(
        races=[race for _, race in upcoming_races],
        race_date=day,
        date_label=f"{day.month}월 {day.day}일 {_WEEKDAYS[day.weekday()]}요일" if day else "",
        race_is_today=day == today,
        has_entries=bool(featured and featured.has_entries),
        awaiting_results=any(
            row.race_date_local == today and row.status != "completed" for row in rows
        ) and day != today,
        prediction_published=featured is not None and featured.id in published_races,
        featured_article=previews[0].article if previews else None,
        next_change_ms=(
            featured.scheduled_at_ms + RACE_START_FOCUS_GRACE_MS
            if featured and featured.scheduled_at_ms is not None else None
        ),
        highlights=highlights,
        highlight_date=highlight_date,
        highlight_is_today=highlight_date == today,
        previews=previews,
    )

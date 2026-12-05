"""Data for the public home page."""

from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from horse_racing.db.models import Race, Racecourse
from horse_racing.web.dashboard import RACE_START_FOCUS_GRACE_MS
from horse_racing.web.formatting import format_clock
from horse_racing.web.insights import latest_win_probabilities
from horse_racing.web.race_articles import load_article_summaries, load_race_article_href
from horse_racing.web.race_scope import active_race_clause

_WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")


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
class HomeData:
    races: list[HomeRace]
    race_date: date | None
    date_label: str
    race_is_today: bool
    prediction_published: bool
    article_href: str | None
    next_change_ms: int | None
    articles: list[dict]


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
            Race.distance_m, Race.grade, Race.field_size,
            Racecourse.name_ko, Racecourse.kra_meet_code,
        )
        .join(Race.racecourse)
        .where(Race.race_date_local == next_day, *upcoming)
        .order_by(
            Race.scheduled_at_ms.asc().nulls_last(),
            Racecourse.kra_meet_code, Race.race_number,
        )
    ).all()
    articles = load_article_summaries(session, include_picks=True, limit=3, latest_first=True)
    if not rows:
        return HomeData([], None, "", False, False, None, None, articles)

    featured = rows[0]
    day = featured.race_date_local
    races = [
        HomeRace(
            course="부산" if row.kra_meet_code == 3 else row.name_ko,
            number=row.race_number,
            start_time=format_clock(row.scheduled_at_ms),
            distance=f"{row.distance_m:,}m",
            grade=(row.grade or "").strip(),
            field_size=row.field_size,
            prediction_href="/analysis?" + urlencode({
                "date": day.isoformat(), "meet": row.kra_meet_code,
                "race_id": row.id, "tab": "forecast",
            }),
        )
        for row in rows
    ]
    return HomeData(
        races=races,
        race_date=day,
        date_label=f"{day.month}월 {day.day}일 {_WEEKDAYS[day.weekday()]}요일",
        race_is_today=day == today,
        prediction_published=bool(latest_win_probabilities(session, [featured.id])),
        article_href=load_race_article_href(
            session, race_date=day, meet_code=featured.kra_meet_code,
            race_number=featured.race_number,
        ),
        next_change_ms=(
            featured.scheduled_at_ms + RACE_START_FOCUS_GRACE_MS
            if featured.scheduled_at_ms is not None else None
        ),
        articles=articles,
    )

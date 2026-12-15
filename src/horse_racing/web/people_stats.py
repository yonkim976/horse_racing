"""Completed starts for jockey, trainer, and owner profiles."""

from sqlalchemy import and_, case, extract, func, select, true
from sqlalchemy.orm import Session

from horse_racing.db.models import (
    Horse,
    Race,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.web import entities
from horse_racing.web.entities import (
    PERFORMANCE_PERIOD_LABELS,
    EntityDetail,
    JockeyPerformanceRow,
    _completed_starts_statement,
    _directory_period_starts,
    _entity_entry_filter,
    _jockey_stats_from_counts,
)
from horse_racing.web.formatting import MAX_NORMAL_FINISH, format_finish_position


def _completed_starts(detail: EntityDetail):
    entity_matches = _entity_entry_filter(detail.kind, detail.id, detail.official_id)
    position = RaceResult.finish_position
    ranked = and_(position.between(1, MAX_NORMAL_FINISH), RaceResult.disqualified.is_(False))
    return (
        _completed_starts_statement()
        .where(entity_matches)
        .with_only_columns(
            RaceEntry.horse_id,
            RaceEntry.horse_number,
            Race.id.label("race_id"),
            Race.racecourse_id,
            Race.race_date_local,
            Race.race_number,
            position.label("finish_position"),
            case((ranked, position)).label("finish"),
            RaceResult.disqualified,
            RaceResult.rank_remark,
            RaceResult.margin_text,
        )
        .subquery()
    )


def _counts(finish, in_period):
    return [
        func.count().filter(in_period),
        *(func.count().filter(in_period, finish == rank) for rank in (1, 2, 3)),
    ]


def _load_periods(
    session: Session, starts,
) -> tuple[list[JockeyPerformanceRow], list[JockeyPerformanceRow]]:
    """Group once by calendar year, using filtered counts for the rolling windows."""
    windows = list(zip(
        PERFORMANCE_PERIOD_LABELS.values(), (*_directory_period_starts(), None), strict=True,
    ))
    columns = []
    for _, start in windows:
        in_period = starts.c.race_date_local >= start if start else true()
        columns.extend(_counts(starts.c.finish, in_period))
    year = extract("year", starts.c.race_date_local)
    totals = [0] * len(columns)
    years = []
    for calendar_year, *counts in session.execute(
        select(year, *columns).select_from(starts).group_by(year).order_by(year.desc())
    ):
        for index, count in enumerate(counts):
            totals[index] += count
        # The unfiltered (career) window is the full record for this year.
        years.append(JockeyPerformanceRow(
            f"{int(calendar_year)}년", _jockey_stats_from_counts(*counts[-4:]),
        ))
    return [
        JockeyPerformanceRow(label, _jockey_stats_from_counts(*totals[offset:offset + 4]), start)
        for (label, start), offset in zip(windows, range(0, len(totals), 4), strict=True)
    ], years


def load_people_stats(session: Session, detail: EntityDetail) -> dict:
    """Read rolling performance, recent results, and most frequent horses for a person."""
    if detail.kind.slug not in {"jockeys", "trainers", "owners"}:
        raise ValueError("Expected a jockey, trainer, or owner profile")

    jockey_detail = detail.jockey_detail
    as_of = jockey_detail.as_of if jockey_detail else entities.today_seoul()
    starts = _completed_starts(detail)
    recent_starts = (
        select(
            starts.c.race_id,
            starts.c.race_date_local,
            Racecourse.name_ko.label("course"),
            starts.c.race_number,
            Horse.name_ko.label("horse_name"),
            Horse.kra_horse_id.label("official_id"),
            starts.c.finish_position,
            starts.c.finish,
            starts.c.disqualified,
            starts.c.rank_remark,
            starts.c.margin_text,
        )
        .join(Racecourse, Racecourse.id == starts.c.racecourse_id)
        .join(Horse, Horse.id == starts.c.horse_id)
        .order_by(
            starts.c.race_date_local.desc(),
            starts.c.race_number.desc(),
            starts.c.race_id.desc(),
            starts.c.horse_number,
        )
        .limit(5)
    )
    horse_counts = _counts(starts.c.finish, true())
    top_horses = (
        select(Horse.name_ko, Horse.kra_horse_id, *horse_counts)
        .join(Horse, Horse.id == starts.c.horse_id)
        .group_by(Horse.name_ko, Horse.kra_horse_id)
        .order_by(horse_counts[0].desc(), Horse.name_ko, Horse.kra_horse_id)
        .limit(10)
    )

    with session.no_autoflush:
        if jockey_detail:
            period_rows, years = jockey_detail.periods, jockey_detail.years
        else:
            period_rows, years = _load_periods(session, starts)
        recent = [
            {
                "race_id": row.race_id,
                "date": row.race_date_local.isoformat(),
                "course": row.course,
                "number": row.race_number,
                "horse_name": row.horse_name,
                "official_id": row.official_id,
                "finish": row.finish,
                "result": format_finish_position(
                    row.finish_position, disqualified=row.disqualified,
                    rank_remark=row.rank_remark, margin_text=row.margin_text,
                )[0],
            }
            for row in session.execute(recent_starts)
        ]
        horses = [
            {
                "name": name,
                "official_id": official_id,
                **_jockey_stats_from_counts(*counts)._asdict(),
            }
            for name, official_id, *counts in session.execute(top_horses)
        ]

    summaries = {
        key: row.stats._asdict()
        for key, row in zip(PERFORMANCE_PERIOD_LABELS, period_rows, strict=True)
    }
    periods = [
        {
            "key": key,
            "label": row.label,
            "start": row.start.isoformat() if row.start else None,
            **summaries[key],
        }
        for key, row in zip(PERFORMANCE_PERIOD_LABELS, period_rows, strict=True)
    ]
    return {
        "as_of": as_of.isoformat(),
        "career": summaries["career"],
        "periods": periods,
        "years": years,
        "recent": recent,
        "horses": horses,
    }

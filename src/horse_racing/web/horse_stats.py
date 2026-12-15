"""Official race records and chart data for horse profiles."""

from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from horse_racing.db.models import (
    Horse,
    Jockey,
    Owner,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
    RaceResult,
    Trainer,
)
from horse_racing.web.entities import EntityDetail
from horse_racing.web.formatting import (
    format_finish_position,
    format_margin,
    format_race_time,
    now_seoul_ms,
    today_seoul,
)
from horse_racing.web.race_articles import _article_race_identity, _published_title, is_article_slug
from horse_racing.web.starts import actual_start_clause

_COUNTS = ("starts", "wins", "seconds", "thirds")
_MISSING = {"", "-", "—", "미상", "미확인"}


def _clean_label(value: str | None) -> str:
    label = (value or "").strip()
    return "—" if label in _MISSING else label


def _identity(row) -> dict:
    return {
        "race_id": row.race_id,
        "date": row.race_date_local.isoformat(),
        "course": row.course,
        "number": row.race_number,
        "distance": row.distance_m,
    }


def _load_links(session: Session, horse_id: int, race_ids: list[int]) -> list[dict]:
    if not race_ids:
        return []
    content = RaceArticle.content
    number = cast(RaceEntry.horse_number, String())
    if session.get_bind().dialect.name == "postgresql":
        runner_name = func.jsonb_extract_path_text(content, "runners", number, "name")
    else:
        runner_name = func.json_extract(content, '$.runners."' + number + '".name')

    statement = (
        select(
            RaceArticle.slug,
            RaceArticle.race_date,
            content["title"].as_string().label("title"),
            content["race"].as_string().label("race_label"),
            Racecourse.kra_meet_code,
            Race.race_number,
        )
        .select_from(RaceEntry)
        .join(RaceEntry.race)
        .join(Race.racecourse)
        .join(RaceEntry.horse)
        .join(RaceArticle, RaceArticle.race_date == Race.race_date_local)
        .where(RaceEntry.horse_id == horse_id, Race.id.in_(race_ids), runner_name == Horse.name_ko)
        .order_by(
            RaceArticle.race_date.desc(),
            Race.race_number.desc(),
            RaceArticle.published_at.desc(),
            RaceArticle.slug,
        )
    )
    links = []
    for row in session.execute(statement):
        if (
            row.race_label
            and row.title
            and is_article_slug(row.slug)
            and _article_race_identity(row.race_label) == (row.kra_meet_code, row.race_number)
        ):
            links.append(
                {
                    "slug": row.slug,
                    "title": _published_title(row.slug, row.title),
                    "date": row.race_date.isoformat(),
                }
            )
            if len(links) == 3:
                break
    return links


def _breakdown(groups: dict, labels: dict) -> list[dict]:
    return [
        {"label": labels[key], **{name: counts[name] for name in _COUNTS}}
        for key, counts in groups.items()
    ]


def load_stats(session: Session, horse_id: int, today: date, *, now_ms: int | None = None) -> dict:
    """Read completed starts, confirmed future cards, and matching published posts."""
    races = (
        select(
            Race.id.label("race_id"),
            Race.race_date_local,
            Race.race_number,
            Race.distance_m,
            Racecourse.name_ko.label("course"),
        )
        .select_from(RaceEntry)
        .join(RaceEntry.race)
        .join(Race.racecourse)
        .where(RaceEntry.horse_id == horse_id)
    )
    history = (
        races.add_columns(
            Race.track_condition,
            Race.grade,
            RaceEntry.horse_number,
            Jockey.kra_jockey_id,
            Trainer.kra_trainer_id,
            Trainer.name_ko.label("trainer"),
            Owner.kra_owner_id,
            Owner.name_ko.label("owner"),
            RaceEntry.jockey_id,
            Jockey.name_ko.label("jockey"),
            RaceEntry.body_weight_kg,
            RaceResult.finish_position,
            RaceResult.finish_time_ms,
            RaceResult.disqualified,
            RaceResult.rank_remark,
            RaceResult.margin_text,
        )
        .join(RaceEntry.result)
        .outerjoin(RaceEntry.jockey)
        .outerjoin(RaceEntry.trainer)
        .outerjoin(RaceEntry.owner)
        .where(
            Race.status == "completed", Race.race_date_local <= today,
            actual_start_clause(allow_time_only=True),
        )
        .order_by(Race.race_date_local.desc(), Race.race_number.desc(), Race.id.desc())
    )
    upcoming = Race.race_date_local > today
    if now_ms is not None:
        upcoming = or_(upcoming, and_(Race.race_date_local == today, Race.scheduled_at_ms > now_ms))
    future = races.where(
        Race.status == "scheduled",
        upcoming,
        RaceEntry.scratched.is_(False),
    ).order_by(
        Race.race_date_local, Race.scheduled_at_ms.asc().nulls_last(), Race.race_number, Race.id
    )

    rows = []
    total = Counter()
    distances = defaultdict(Counter)
    conditions = defaultdict(Counter)
    jockeys = defaultdict(Counter)
    jockey_names = {}
    with session.no_autoflush:
        for entry in session.execute(history):
            result, _, special = format_finish_position(
                entry.finish_position, disqualified=entry.disqualified,
                rank_remark=entry.rank_remark, margin_text=entry.margin_text,
            )
            finish = None if special else entry.finish_position
            condition = _clean_label(entry.track_condition)
            jockey = _clean_label(entry.jockey)
            milliseconds = entry.finish_time_ms or 0
            finish_time = format_race_time(milliseconds if milliseconds > 0 else None)
            rows.append(
                {
                    **_identity(entry),
                    "finish": finish,
                    "result": result,
                    "jockey": jockey,
                    "jockey_id": entry.kra_jockey_id,
                    "trainer": _clean_label(entry.trainer),
                    "trainer_id": entry.kra_trainer_id,
                    "owner": _clean_label(entry.owner),
                    "owner_id": entry.kra_owner_id,
                    "grade": _clean_label(entry.grade),
                    "number_in_race": entry.horse_number,
                    "margin": format_margin(entry.margin_text, missing="-"),
                    "time": finish_time,
                    "condition": condition,
                    "weight": entry.body_weight_kg or None,
                }
            )
            count = {
                "starts": 1,
                "wins": int(finish == 1),
                "seconds": int(finish == 2),
                "thirds": int(finish == 3),
            }
            total.update(count)
            distances[entry.distance_m].update(count)
            if condition != "—":
                conditions[condition].update(count)
            if entry.jockey_id is not None and jockey != "—":
                jockeys[entry.jockey_id].update(count)
                jockey_names[entry.jockey_id] = jockey

        future_entries = session.execute(future).all()
        race_ids = [row["race_id"] for row in rows] + [entry.race_id for entry in future_entries]
        links = _load_links(session, horse_id, race_ids)

    return {
        **{name: total[name] for name in _COUNTS},
        "rows": rows,
        "distances": _breakdown(
            dict(sorted(distances.items())), {distance: f"{distance:,}m" for distance in distances}
        ),
        "conditions": _breakdown(conditions, {condition: condition for condition in conditions}),
        "jockeys": _breakdown(
            dict(sorted(jockeys.items(), key=lambda pair: -pair[1]["starts"])), jockey_names
        ),
        "upcoming": _identity(future_entries[0]) if future_entries else None,
        "links": links,
    }


HORSE_VIDEOS = {
    "0045769": ("gfykA0bELxE", "그랑프리 복기 · 강풍마의 역전", "recap.webp"),
    "0045340": ("lz45gE6cnYg", "글로벌히트의 첫 출마표 읽기", "guide-3.jpg"),
}


def horse_workspace(session: Session, detail: EntityDetail) -> dict:
    stats = load_stats(session, detail.id, today_seoul(), now_ms=now_seoul_ms())
    weights = [(r["date"], r["weight"]) for r in stats["rows"] if r["weight"]][:8][::-1]
    points = []
    if len(weights) >= 4:
        low, high = min(v for _, v in weights), max(v for _, v in weights)
        for i, (when, val) in enumerate(weights):
            x = 32 + 476 * i / (len(weights) - 1)
            y = 85 if high == low else 133 - 96 * (val - low) / (high - low)
            points.append((round(x, 1), round(y, 1), when, val))
    return dict(
        d=detail, meta=dict(detail.meta_rows), stats=stats, points=points, videos=HORSE_VIDEOS
    )

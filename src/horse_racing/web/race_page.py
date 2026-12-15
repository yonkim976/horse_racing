from __future__ import annotations

import re
from dataclasses import dataclass, replace
from itertools import combinations, groupby, permutations
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from horse_racing.db.models import (
    EntryEquipment,
    Horse,
    JockeyChange,
    OddsSnapshot,
    Race,
    RaceEntry,
    RacePassingGroup,
    RaceScratch,
    RaceStewardReport,
)
from horse_racing.parsers.race_section import MEET_SECTION_SPECS
from horse_racing.services.section_read import (
    load_official_segment_times,
    load_section_observations,
)
from horse_racing.web.dashboard import EntryRow, _entry_finish, _entry_row, race_status
from horse_racing.web.entry_preview import load_entry_previews
from horse_racing.web.formatting import (
    MAX_NORMAL_FINISH,
    display_race_title,
    dividend_label,
    format_clock,
    format_finish_position,
    format_odds,
    format_race_time,
)
from horse_racing.web.race_care import load_race_care
from horse_racing.web.race_scope import active_race_clause, is_retired_halla_race
from horse_racing.web.race_video import race_video_url
from horse_racing.web.racecourse import (
    RacecourseMapView,
    build_racecourse_map,
    jeju_checkpoint_point,
)

SECTION_LABELS: dict[str, str] = {
    "S1F": "S1F",
    "1C": "1C",
    "2C": "2C",
    "3C": "3C",
    "4C": "4C",
    "G8F": "G8F",
    "G6F": "G6F",
    "G4F": "G4F",
    "G3F": "G3F",
    "G2F": "G2F",
    "G1F": "G1F",
}

FINISH_LABEL = "FIN"
OFFICIAL_SEGMENT_ORDER = ("S-1F", "10-8F", "8-6F", "6-4F", "4-2F", "2F-G")


@dataclass(frozen=True, slots=True)
class SectionColumn:
    code: str
    label: str
    aliases: tuple[str, ...] = ()
    location: str = ""
    segment_label: str = ""
    segment_distance: str = ""

    @property
    def codes(self) -> tuple[str, ...]:
        return (self.code, *self.aliases)


@dataclass(frozen=True, slots=True)
class SectionCell:
    position: str
    segment_time: str
    cumulative_time: str
    sort_position: int
    position_inferred: bool = False


@dataclass(frozen=True, slots=True)
class SectionEntryRow:
    horse_id: str
    horse_number: int
    horse_name: str
    finish_position: str
    finish_sort: int
    cells: list[SectionCell]
    closing_600: str = "—"
    closing_200: str = "—"
    finish_time_ms: int | None = None
    finish_margin: str = ""


@dataclass(frozen=True, slots=True)
class RaceJockeyChangeRow:
    horse_number: int
    horse_name: str
    horse_id: str | None
    before_name: str
    after_name: str
    reason: str


@dataclass(frozen=True, slots=True)
class RaceScratchRow:
    horse_number: str
    horse_name: str
    horse_id: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class RaceEquipmentRow:
    horse_number: str
    horse_name: str
    horse_id: str | None
    equipment: str
    bleeding: str
    illness: str


@dataclass(frozen=True, slots=True)
class StewardReportView:
    weather: str
    members: str
    judgement: str
    additional_judgement: str
    jockey_change_note: str


@dataclass(frozen=True, slots=True)
class DividendRow:
    selection: str
    odds: str


@dataclass(frozen=True, slots=True)
class DividendPool:
    bet_type: str
    label: str
    rows: list[DividendRow]


@dataclass(frozen=True, slots=True)
class RacePageData:
    id: int
    course_name: str
    meet_code: int
    race_number: int
    date_label: str
    date_iso: str
    start_time: str
    distance_m: int
    distance: str
    grade: str
    race_name: str
    show_grade: bool
    weather_track: str
    status: str
    status_label: str
    racecourse_map: RacecourseMapView | None
    entries: list[EntryRow]
    section_columns: list[SectionColumn]
    section_rows: list[SectionEntryRow]
    official_segment_columns: list[str]
    official_segment_rows: list[tuple[SectionEntryRow, list[str]]]
    has_sections: bool
    chart_data: dict[str, object]
    map_checkpoints: list[dict]
    back_query: str
    prev_race_id: int | None
    next_race_id: int | None
    dividends: list[DividendPool]
    dividend_board: dict[str, object] | None
    jockey_changes: list[RaceJockeyChangeRow]
    scratches: list[RaceScratchRow]
    equipment: list[RaceEquipmentRow]
    steward_report: StewardReportView | None
    video_url: str | None = None
    care: dict | None = None


def _effective_sections(entry: RaceEntry):
    if hasattr(entry, "_effective_sections"):
        return entry._effective_sections
    return entry.section_results


def load_race_page(session: Session, *, race_id: int) -> RacePageData | None:
    race = session.scalar(
        select(Race)
        .where(Race.id == race_id)
        .options(
            joinedload(Race.racecourse),
            selectinload(Race.entries).joinedload(RaceEntry.horse),
            selectinload(Race.entries).joinedload(RaceEntry.jockey),
            selectinload(Race.entries).joinedload(RaceEntry.trainer),
            selectinload(Race.entries).joinedload(RaceEntry.owner),
            selectinload(Race.entries).joinedload(RaceEntry.result),
        )
    )
    if race is None or is_retired_halla_race(race):
        return None

    section_map = load_section_observations(session, [entry.id for entry in race.entries])
    official_segments = load_official_segment_times(session, [entry.id for entry in race.entries])
    for entry in race.entries:
        entry._effective_sections = section_map.get(entry.id, [])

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
    entries = [_entry_row(entry, odds, previews.get(entry.horse_id)) for entry in race.entries]
    entries.sort(key=lambda entry: (entry.finish_sort, entry.horse_number))

    section_columns = _section_columns(race)
    section_rows = _section_rows(
        race.entries,
        section_columns,
        meet_code=race.racecourse.kra_meet_code,
    )
    segment_codes = [
        code for code in OFFICIAL_SEGMENT_ORDER
        if any(code in values for values in official_segments.values())
    ]
    entry_ids_by_number = {entry.horse_number: entry.id for entry in race.entries}
    official_segment_rows = [
        (
            row,
            [
                format_race_time(
                    official_segments.get(entry_ids_by_number[row.horse_number], {}).get(code)
                )
                for code in segment_codes
            ],
        )
        for row in section_rows
    ]
    passing_notations = {
        group.point_code: group.notation_raw
        for group in session.scalars(
            select(RacePassingGroup).where(RacePassingGroup.race_id == race.id)
        )
    }
    chart_data = build_section_chart_data(section_columns, section_rows, passing_notations)
    condition_parts = [part for part in (race.weather, race.track_condition) if part]
    if race.track_moisture_percent is not None:
        condition_parts.append(f"함수율 {race.track_moisture_percent:g}%")
    status, status_label = race_status(race.status, race.scheduled_at_ms)
    meet_code = race.racecourse.kra_meet_code
    back_query = f"date={race.race_date_local.isoformat()}&meet={meet_code}&race_id={race.id}"
    title = display_race_title(race.grade, race.race_name)
    grade = race.grade or "등급 정보 없음"
    prev_race_id, next_race_id = _neighbor_race_ids(session, race)
    dividends, dividend_board = _load_dividends(session, race)

    return RacePageData(
        care=load_race_care(session, race),
        video_url=race_video_url(meet_code=meet_code, race_date=race.race_date_local,
                                 race_number=race.race_number, status=race.status),
        id=race.id,
        course_name=race.racecourse.name_ko,
        meet_code=meet_code,
        race_number=race.race_number,
        date_label=race.race_date_local.strftime("%Y.%m.%d"),
        date_iso=race.race_date_local.isoformat(),
        start_time=format_clock(race.scheduled_at_ms),
        distance_m=race.distance_m,
        distance=f"{race.distance_m:,}m",
        grade=grade,
        race_name=title,
        show_grade=bool(race.grade) and grade != title,
        weather_track=" · ".join(condition_parts) or "주로 정보 없음",
        status=status,
        status_label=status_label,
        racecourse_map=build_racecourse_map(
            meet_code=meet_code,
            distance_m=race.distance_m,
        ),
        entries=entries,
        section_columns=section_columns,
        section_rows=section_rows,
        official_segment_columns=segment_codes,
        official_segment_rows=official_segment_rows,
        has_sections=bool(section_columns),
        chart_data=chart_data,
        map_checkpoints=_map_checkpoints(race.distance_m, section_columns)
        if meet_code == 2 else _seoul_map_checkpoints(section_columns),
        back_query=back_query,
        prev_race_id=prev_race_id,
        next_race_id=next_race_id,
        dividends=dividends,
        dividend_board=dividend_board,
        jockey_changes=_load_race_jockey_changes(
            session,
            meet_code=meet_code,
            race_date=race.race_date_local,
            race_number=race.race_number,
        ),
        scratches=_load_race_scratches(
            session,
            meet_code=meet_code,
            race_date=race.race_date_local,
            race_number=race.race_number,
        ),
        equipment=_load_race_equipment(
            session,
            meet_code=meet_code,
            race_date=race.race_date_local,
            race_number=race.race_number,
        ),
        steward_report=_load_steward_report(
            session,
            meet_code=meet_code,
            race_date=race.race_date_local,
            race_number=race.race_number,
        ),
    )


def _neighbor_race_ids(session: Session, race: Race) -> tuple[int | None, int | None]:
    rows = list(
        session.execute(
            select(Race.id, Race.race_number)
            .join(Race.racecourse)
            .where(
                Race.racecourse_id == race.racecourse_id,
                Race.race_date_local == race.race_date_local,
                active_race_clause(),
            )
            .order_by(Race.race_number)
        )
    )
    previous_id: int | None = None
    next_id: int | None = None
    for index, (race_id, _number) in enumerate(rows):
        if race_id != race.id:
            continue
        if index > 0:
            previous_id = rows[index - 1][0]
        if index + 1 < len(rows):
            next_id = rows[index + 1][0]
        break
    return previous_id, next_id


_DIVIDEND_POOL_ORDER = ("WIN", "PLC", "QNL", "EXA", "QPL", "QLA", "TLA", "TRI")


def _selection_key(numbers: tuple[int, ...], *, ordered: bool) -> str:
    values = numbers if ordered else sorted(numbers)
    return "-".join(str(number) for number in values)


def _paying_orders(by_position: dict[int, list[int]], size: int) -> list[tuple[int, ...]]:
    """Expand equal official ranks where they fill a paying finish position."""
    orders: list[tuple[int, ...]] = [()]
    place = 1
    while place <= size:
        tied = by_position.get(place)
        if not tied:
            return []
        choices = list(permutations(tied, min(len(tied), size - place + 1)))
        orders = [order + choice for order in orders for choice in choices]
        place += len(tied)
    return orders


def _result_dividend_keys(
    finishes: list[tuple[int, int]],
    *,
    starter_count: int,
) -> list[tuple[str, str]]:
    """Return the selection keys whose saved closing odds are official dividends."""
    by_position: dict[int, list[int]] = {}
    for number, position in finishes:
        if 1 <= position <= MAX_NORMAL_FINISH:
            by_position.setdefault(position, []).append(number)
    for numbers in by_position.values():
        numbers.sort()
    keys: list[tuple[str, str]] = [("WIN", str(number)) for number in by_position.get(1, [])]
    if starter_count >= 8:
        place_positions = (1, 2, 3)
    elif starter_count >= 5:
        place_positions = (1, 2)
    else:
        place_positions = ()
    for position in place_positions:
        keys.extend(("PLC", str(number)) for number in by_position.get(position, []))
    if starter_count >= 3:
        for pair in _paying_orders(by_position, 2):
            keys.append(("QNL", _selection_key(pair, ordered=False)))
            keys.append(("EXA", _selection_key(pair, ordered=True)))
    if starter_count >= 5:
        triples = _paying_orders(by_position, 3)
        if triples:
            # Quinella place also pays the pair of two dead-heating third-place horses.
            placed = [
                number for position in (1, 2, 3) for number in by_position.get(position, [])
            ]
            keys.extend(
                ("QPL", _selection_key(pair, ordered=False))
                for pair in combinations(placed, 2)
            )
        for placed in triples:
            keys.append(("TLA", _selection_key(placed, ordered=False)))
            keys.append(("TRI", _selection_key(placed, ordered=True)))
    return list(dict.fromkeys(keys))


def _board_kind(bet_type: str) -> str:
    return {
        "WIN": "list",
        "PLC": "list",
        "QNL": "triangle",
        "QPL": "triangle",
        "QLA": "triangle",
        "EXA": "square",
        "TLA": "trio",
        "TRI": "trifecta",
    }.get(bet_type, "list")


def _expected_board_size(kind: str, runner_count: int) -> int:
    if runner_count <= 0:
        return 0
    if kind == "list":
        return runner_count
    if kind == "triangle":
        return runner_count * (runner_count - 1) // 2
    if kind == "square":
        return runner_count * (runner_count - 1)
    if kind == "trio":
        return runner_count * (runner_count - 1) * (runner_count - 2) // 6
    if kind == "trifecta":
        return runner_count * (runner_count - 1) * (runner_count - 2)
    return runner_count


def _load_dividends(
    session: Session, race: Race
) -> tuple[list[DividendPool], dict[str, object] | None]:
    finishes = []
    numbers = []
    for entry in race.entries:
        label, _, special = _entry_finish(entry, show_code=False)
        if not special or label in {"실격", "주행중지"}:
            numbers.append(entry.horse_number)
        position = entry.result.finish_position if entry.result is not None else None
        if not special and position is not None:
            finishes.append((entry.horse_number, position))
    wanted = _result_dividend_keys(finishes, starter_count=len(numbers))
    if not wanted:
        return [], None
    odds: dict[tuple[str, str], tuple[int, float]] = {}
    for row in session.scalars(select(OddsSnapshot).where(OddsSnapshot.race_id == race.id)):
        key = (row.bet_type, row.selection_key)
        current = odds.get(key)
        if current is None or row.observed_at_ms >= current[0]:
            odds[key] = (row.observed_at_ms, row.odds)
    grouped: dict[str, list[DividendRow]] = {}
    for bet_type, selection in wanted:
        stored = odds.get((bet_type, selection))
        if stored is None and bet_type == "QPL":
            stored = odds.get(("QLA", selection))
            bet_type = "QLA" if stored is not None else bet_type
        if stored is None:
            continue
        grouped.setdefault(bet_type, []).append(
            DividendRow(selection=selection, odds=format_odds(stored[1]))
        )
    pools = [
        DividendPool(bet_type=bet_type, label=dividend_label(bet_type), rows=grouped[bet_type])
        for bet_type in _DIVIDEND_POOL_ORDER
        if grouped.get(bet_type)
    ]
    if not pools:
        return [], None
    numbers.sort()
    win_axis = next((int(selection) for bet_type, selection in wanted if bet_type == "WIN"), None)
    payload: dict[str, object] = {}
    for pool in pools:
        kind = _board_kind(pool.bet_type)
        quotes = {
            selection: format_odds(stored[1])
            for (bet_type, selection), stored in odds.items()
            if bet_type == pool.bet_type
        }
        winners = [row.selection for row in pool.rows]
        axis = win_axis
        if kind == "trifecta" and winners:
            axis = int(winners[0].split("-", 1)[0])
        elif kind == "trio" and winners and axis not in {
            int(part) for part in winners[0].split("-")
        }:
            axis = int(winners[0].split("-", 1)[0])
        expected = _expected_board_size(kind, len(numbers))
        payload[pool.bet_type] = {
            "label": pool.label,
            "kind": kind,
            "winners": winners,
            "quotes": quotes,
            "axis": axis,
            "partial": expected > len(quotes),
        }
    return pools, {"numbers": numbers, "pools": payload}


def _load_race_jockey_changes(
    session: Session,
    *,
    meet_code: int,
    race_date,
    race_number: int,
) -> list[RaceJockeyChangeRow]:
    rows = list(
        session.scalars(
            select(JockeyChange)
            .options(joinedload(JockeyChange.horse))
            .where(
                JockeyChange.meet_code == meet_code,
                JockeyChange.race_date_local == race_date,
                JockeyChange.race_number == race_number,
            )
            .order_by(JockeyChange.horse_number)
        )
    )
    return [
        RaceJockeyChangeRow(
            horse_number=row.horse_number,
            horse_name=_horse_name(session, row.horse_id),
            horse_id=row.horse.kra_horse_id if row.horse else None,
            before_name=row.jockey_before_name or "—",
            after_name=row.jockey_after_name or "—",
            reason=row.reason or "—",
        )
        for row in rows
    ]


def _load_race_scratches(
    session: Session,
    *,
    meet_code: int,
    race_date,
    race_number: int,
) -> list[RaceScratchRow]:
    rows = list(
        session.scalars(
            select(RaceScratch)
            .options(joinedload(RaceScratch.horse))
            .where(
                RaceScratch.meet_code == meet_code,
                RaceScratch.race_date_local == race_date,
                RaceScratch.race_number == race_number,
            )
            .order_by(RaceScratch.horse_number)
        )
    )
    return [
        RaceScratchRow(
            horse_number=str(row.horse_number) if row.horse_number is not None else "—",
            horse_name=_horse_name(session, row.horse_id),
            horse_id=row.horse.kra_horse_id if row.horse else None,
            reason=row.reason or "—",
        )
        for row in rows
    ]


def _load_race_equipment(
    session: Session,
    *,
    meet_code: int,
    race_date,
    race_number: int,
) -> list[RaceEquipmentRow]:
    rows = list(
        session.scalars(
            select(EntryEquipment)
            .options(joinedload(EntryEquipment.horse))
            .where(
                EntryEquipment.meet_code == meet_code,
                EntryEquipment.race_date_local == race_date,
                EntryEquipment.race_number == race_number,
            )
            .order_by(EntryEquipment.horse_number)
        )
    )
    return [
        RaceEquipmentRow(
            horse_number=str(row.horse_number) if row.horse_number is not None else "—",
            horse_name=_horse_name(session, row.horse_id),
            horse_id=row.horse.kra_horse_id if row.horse else None,
            equipment=row.equipment_raw or "—",
            bleeding=(
                f"{row.bleeding_count}회"
                if row.bleeding_count is not None
                else "—"
            ),
            illness=row.illness_note or "—",
        )
        for row in rows
        if row.equipment_raw or row.bleeding_count or row.illness_note
    ]


def _load_steward_report(
    session: Session,
    *,
    meet_code: int,
    race_date,
    race_number: int,
) -> StewardReportView | None:
    row = session.scalar(
        select(RaceStewardReport).where(
            RaceStewardReport.meet_code == meet_code,
            RaceStewardReport.race_date_local == race_date,
            RaceStewardReport.race_number == race_number,
        )
    )
    if row is None:
        return None
    return StewardReportView(
        weather=row.weather or "—",
        members=row.members or "—",
        judgement=row.judgement or "—",
        additional_judgement=row.additional_judgement or "—",
        jockey_change_note=row.jockey_change_note or "—",
    )


def _horse_name(session: Session, horse_id: int | None) -> str:
    if horse_id is None:
        return "—"
    horse = session.get(Horse, horse_id)
    return horse.name_ko if horse is not None else "—"


def build_section_chart_data(
    columns: list[SectionColumn],
    rows: list[SectionEntryRow],
    passing_notations: dict[str, str] | None = None,
) -> dict[str, object]:
    if not columns or not rows:
        return {"labels": [], "series": [], "maxPosition": 0}

    labels = [column.label for column in columns]
    series: list[dict[str, object]] = []
    max_position = 1

    for row in rows:
        positions: list[int | None] = []
        segment_times: list[str] = []
        cumulative_times: list[str] = []
        for cell in row.cells:
            pos = cell.sort_position if cell.sort_position < 90 else None
            positions.append(pos)
            segment_times.append(cell.segment_time if cell.segment_time != "—" else "")
            cumulative_times.append(
                cell.cumulative_time if cell.cumulative_time != "—" else ""
            )
            if pos is not None:
                max_position = max(max_position, pos)

        series.append(
            {
                "horseId": row.horse_id,
                "horseNumber": row.horse_number,
                "horseName": row.horse_name,
                "finishSort": row.finish_sort if row.finish_sort < 900 else 999,
                "positions": positions,
                "segmentTimes": segment_times,
                "cumulativeTimes": cumulative_times,
                "positionsInferred": [cell.position_inferred for cell in row.cells],
                "finishTimeMs": row.finish_time_ms,
                "finishMargin": row.finish_margin,
            }
        )

    known_numbers = {row.horse_number for row in rows}
    finish_offsets = cumulative_finish_margins(rows)
    checkpoints = []
    for index, column in enumerate(columns):
        notation = next(
            (passing_notations[code] for code in column.codes
             if passing_notations and passing_notations.get(code)),
            "",
        )
        groups = parse_passing_groups(notation, known_numbers)
        official = bool(groups)
        offset = 0.0
        for group in groups:
            offset += {",": 1.5, "-": 3.5, "=": 7.5, "≡": 10.0}.get(group["gap"], 0.0)
            group["distanceLengths"] = offset
        if not groups:
            groups = [
                {"horses": [row.horse_number], "gap": ",", "distanceLengths":
                 finish_offsets.get(row.horse_number) if column.code == FINISH_LABEL else None}
                for row in sorted(rows, key=lambda row: (row.cells[index].sort_position,
                                                        row.horse_number))
                if 0 < row.cells[index].sort_position < 90
            ]
        checkpoints.append({
            "label": column.label,
            "location": column.location,
            "notation": notation,
            "mode": "official" if official else "finish" if column.code == FINISH_LABEL else "rank",
            "groups": groups,
        })

    return {
        "labels": labels,
        "segmentLabels": [f"{c.segment_label} ({c.segment_distance})" if c.segment_label
                          else "구간" for c in columns],
        "series": series,
        "maxPosition": max_position,
        "checkpoints": checkpoints,
    }


def parse_finish_margin(value: str) -> float | None:
    """Numeric margins are lengths; anatomical terms use display-only representatives.

    KRA's race guide lists nose/head/neck as physical ranges and one length as
    about 2.4m. These small display values are estimates, not official conversions.
    https://park.kra.co.kr/race_guide_.pdf
    """
    value = value.strip().replace("마신", "").strip()
    if not value or len(value) > 50:
        return None
    special = {"코": 0.05, "머리": 0.15, "목": 0.3, "동착": 0, "동": 0, "대차": 10}
    if value in special:
        return special[value]
    fractions = {"¼": .25, "½": .5, "¾": .75, "⅛": .125, "⅜": .375,
                 "⅝": .625, "⅞": .875}
    mixed = re.fullmatch(r"(\d*)\s*([¼½¾⅛⅜⅝⅞])", value)
    if mixed:
        return int(mixed[1] or 0) + fractions[mixed[2]]
    fraction = re.fullmatch(r"(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)", value)
    if fraction and int(fraction[3]) > 0:
        return int(fraction[1] or 0) + int(fraction[2]) / int(fraction[3])
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    return None


def cumulative_finish_margins(rows: list[SectionEntryRow]) -> dict[int, float | None]:
    """Official margins compare consecutive placings, so accumulate from the winner.

    A missing placing or margin breaks the cumulative chain. Equal placings share
    one offset, even if each tied runner repeats the same margin to the prior place.
    """
    output = {}
    total: float | None = 0.0
    expected_rank = 1
    finishers = sorted((row for row in rows if 0 < row.finish_sort < 90),
                       key=lambda row: (row.finish_sort, row.horse_number))
    for rank, tied in groupby(finishers, key=lambda row: row.finish_sort):
        batch = list(tied)
        if rank != expected_rank:
            total = None
        if rank == 1:
            total = 0.0
        elif total is not None:
            margins = {parse_finish_margin(row.finish_margin) for row in batch}
            margins.discard(None)
            if len(batch) > 1 and len(margins) > 1:
                margins.discard(0.0)  # "동착" may accompany a shared margin.
            if len(margins) == 1:
                total = round(total + margins.pop(), 4)
            else:
                total = None
        for row in batch:
            output[row.horse_number] = total
        expected_rank = rank + len(batch)
    return output


def parse_passing_groups(notation: str, known_numbers: set[int]) -> list[dict[str, object]]:
    """Keep official parenthesized packs and separators; never infer packs from ranks."""
    compact = re.sub(r"\s+", "", notation)
    if not compact or len(compact) > 500:
        return []
    tokens = list(re.finditer(r"\(\^?\d+(?:,\^?\d+)*\)|\^?\d+", compact))
    groups = []
    seen: set[int] = set()
    end = 0
    for token in tokens:
        separator = compact[end:token.start()]
        if (groups and not re.fullmatch(r",|-+|=+|≡+", separator)) or (not groups and separator):
            return []
        horses = [int(number) for number in re.findall(r"\d+", token.group())]
        if len(horses) != len(set(horses)) or any(
            horse not in known_numbers or horse in seen for horse in horses
        ):
            return []
        groups.append({"horses": horses, "gap": separator})
        seen.update(horses)
        end = token.end()
    return groups if end == len(compact) else []


def _section_columns(race: Race) -> list[SectionColumn]:
    present_codes = {
        section.section_code
        for entry in race.entries
        for section in _effective_sections(entry)
    }
    if not present_codes:
        return []

    preferred = [spec.code for spec in MEET_SECTION_SPECS.get(race.racecourse.kra_meet_code, [])]
    preferred_index = {code: index for index, code in enumerate(preferred)}
    cumulative_by_code: dict[str, list[int]] = {code: [] for code in present_codes}
    for entry in race.entries:
        cumulative = _entry_cumulative_times(
            entry,
            meet_code=race.racecourse.kra_meet_code,
        )
        for code in present_codes:
            value = cumulative.get(code)
            if value is not None:
                cumulative_by_code[code].append(value)
    ordered = sorted(
        present_codes,
        key=lambda code: (
            median(cumulative_by_code[code]) if cumulative_by_code[code] else float("inf"),
            preferred_index.get(code, len(preferred)),
            code,
        ),
    )
    if race.racecourse.kra_meet_code in (3, 4):
        from horse_racing.web.busan_diagram import timing_points
        busan_positions = timing_points(race.distance_m)
        ordered.sort(key=lambda code: busan_positions.get(code, float("inf")))
    # Compare normalized elapsed times, never the raw closing-window durations.
    # Require multiple matching horses and no conflicting time/rank observations.
    observations = [
        (
            _entry_cumulative_times(entry, meet_code=race.racecourse.kra_meet_code),
            {section.section_code: section.position for section in _effective_sections(entry)},
        )
        for entry in race.entries
    ]

    def equivalent(left: str, right: str) -> bool:
        if race.racecourse.kra_meet_code == 1:
            partner = {1000: "3C", 1600: "2C", 1700: "1C"}.get(race.distance_m)
            if partner is None or {left, right} != {"S1F", partner}:
                return False
        if race.racecourse.kra_meet_code in (3, 4):
            if (busan_positions.get(left) is None
                    or busan_positions.get(left) != busan_positions.get(right)):
                return False
        matches = 0
        for times, positions in observations:
            if left in times and right in times:
                if times[left] != times[right]:
                    return False
                matches += 1
            if positions.get(left) is not None and positions.get(right) is not None:
                if positions[left] != positions[right]:
                    return False
        return matches >= 2

    groups: list[list[str]] = []
    for code in ordered:
        group = next((group for group in groups if all(equivalent(code, c) for c in group)), None)
        if group is None:
            groups.append([code])
        else:
            group.append(code)
    columns = []
    for group in groups:
        group.sort(key=lambda code: (preferred_index.get(code, len(preferred)), code))
        columns.append(SectionColumn(
            code=group[0],
            label="/".join(SECTION_LABELS.get(code, code) for code in group),
            aliases=tuple(group[1:]),
        ))
    columns.append(SectionColumn(code=FINISH_LABEL, label=FINISH_LABEL))
    if race.racecourse.kra_meet_code == 2:
        columns = _jeju_column_descriptions(columns, race.distance_m)
    elif race.racecourse.kra_meet_code == 1:
        columns = _seoul_column_descriptions(columns, race.distance_m)
    elif race.racecourse.kra_meet_code in (3, 4):
        columns = _busan_column_descriptions(columns, race.distance_m)
    return columns


def _busan_column_descriptions(columns, distance):
    from horse_racing.web.busan_diagram import timing_points

    points = timing_points(distance)
    previous, label = 0, "START"
    result = []
    for column in columns:
        point = points.get(column.code)
        length = point - previous if point is not None and previous is not None else None
        result.append(
            replace(
                column,
                location="결승"
                if column.code == "FIN"
                else f"출발 후 {point:,}m"
                if point is not None
                else "위치 미확인",
                segment_label=f"{label} → {column.label}",
                segment_distance=f"{length:,}m"
                if length is not None and length > 0
                else "동일 지점"
                if length == 0
                else "거리 확인 필요",
            )
        )
        previous, label = point, column.label
    return result


def _seoul_column_descriptions(columns: list[SectionColumn], distance: int) -> list[SectionColumn]:
    # Corner distances depend on the course/start configuration. Do not transfer
    # Jeju's positions or the generic outer-course guide to every Seoul route.
    points = {"S1F": 200, "G3F": distance - 600, "G1F": distance - 200, "FIN": distance}
    previous, previous_label = 0, "START"
    result = []
    for column in columns:
        point = points.get(column.code)
        location = ("출발 후 200m" if column.code == "S1F" else
                    "결승" if column.code == "FIN" else
                    f"결승 {distance - point}m 전" if point is not None else
                    f"{column.code[0]}코너 · 거리별 주로 기준")
        length = point - previous if point is not None and previous is not None else None
        result.append(replace(column, location=location,
                              segment_label=f"{previous_label} → {column.label}",
                              segment_distance=f"{length:,}m" if length is not None and length > 0
                              else "코너 포함 · 거리 미확정"))
        previous, previous_label = point, column.label
    return result


def _seoul_map_checkpoints(columns: list[SectionColumn]) -> list[dict]:
    return [dict(index=i, number=i + 1, label=c.label, location=c.location,
                 segment=c.segment_label, length=c.segment_distance)
            for i, c in enumerate(columns)]


def _jeju_column_descriptions(columns: list[SectionColumn], distance: int) -> list[SectionColumn]:
    early = 210 if distance in (1110, 1610) else 200
    points = {"S1F": early, "1C": distance - 1400, "2C": distance - 1200,
              "3C": distance - 600, "G3F": distance - 600,
              "4C": distance - 400, "G1F": distance - 200, "FIN": distance}
    previous_point, previous_label, previous_approximate = 0, "START", False
    described = []
    for column in columns:
        point = points.get(column.code)
        approximate = any(code in ("1C", "2C", "3C", "4C") for code in column.codes)
        valid = point is not None and 0 <= point <= distance
        location = ""
        if valid:
            location = (f"출발 후 {early}m" if column.code == "S1F" else
                        "결승" if column.code == "FIN" else
                        f"결승 {'약 ' if approximate else ''}{distance - point}m 전")
        length = point - previous_point if valid and previous_point is not None else None
        segment_distance = (
            "동일 지점" if length == 0 else
            f"{'약 ' if approximate or previous_approximate else ''}{length:,}m"
            if length is not None and length > 0 else "거리 확인 필요"
        )
        described.append(replace(column, location=location,
                                 segment_label=f"{previous_label} → {column.label}",
                                 segment_distance=segment_distance))
        previous_point = point if valid else None
        previous_label, previous_approximate = column.label, approximate
    return described


def _map_checkpoints(distance: int, columns: list[SectionColumn]) -> list[dict]:
    early = 210 if distance in (1110, 1610) else 200
    remaining = {"S1F": distance - early, "1C": 1400, "2C": 1200,
                 "3C": 600, "G3F": 600, "4C": 400, "G1F": 200, "FIN": 0}
    result = []
    previous = 0
    for index, column in enumerate(columns):
        left = remaining.get(column.code)
        if left is None or not 0 <= left <= distance:
            continue
        point = jeju_checkpoint_point(left)
        elapsed = distance - left
        result.append(dict(index=index, number=len(result) + 1, label=column.label,
                           location=column.location, segment=column.segment_label,
                           length=column.segment_distance, elapsed=elapsed, remaining=left,
                           start=previous, span=max(0, elapsed-previous), x=point.x, y=point.y))
        previous = elapsed
    return result


def _section_rows(
    entries: list[RaceEntry],
    columns: list[SectionColumn],
    *,
    meet_code: int,
) -> list[SectionEntryRow]:
    if not columns:
        return []

    inferred_positions = _derived_section_positions(
        entries,
        columns,
        meet_code=meet_code,
    )
    rows: list[SectionEntryRow] = []
    for entry in entries:
        by_code = {section.section_code: section for section in _effective_sections(entry)}
        finish_label, finish_sort, _special = _entry_finish(entry)
        cumulative = _entry_cumulative_times(entry, meet_code=meet_code)
        cells: list[SectionCell] = []
        previous_cumulative_ms = 0
        for column in columns:
            cumulative_ms = _column_time(cumulative, column)
            segment_ms = None
            same_checkpoint = (
                cumulative_ms is not None
                and previous_cumulative_ms is not None
                and previous_cumulative_ms > 0
                and cumulative_ms == previous_cumulative_ms
            )
            if (cumulative_ms is not None and previous_cumulative_ms is not None
                    and cumulative_ms >= previous_cumulative_ms):
                segment_ms = cumulative_ms - previous_cumulative_ms
            # Missing checkpoints must not turn the following cell into a longer interval.
            previous_cumulative_ms = cumulative_ms
            if column.code == FINISH_LABEL:
                position = None
                position_inferred = False
            else:
                position = next(
                    (by_code[code].position for code in column.codes
                     if code in by_code and by_code[code].position is not None), None
                )
                position_inferred = position is None and cumulative_ms is not None
                if position_inferred:
                    position = inferred_positions.get(column.code, {}).get(
                        entry.horse_number
                    )
            cell = _section_cell(
                position,
                segment_ms,
                cumulative_ms,
                position_inferred=position_inferred,
                same_checkpoint=same_checkpoint,
            )
            if column.code == FINISH_LABEL:
                cell = replace(cell, position=finish_label, sort_position=finish_sort)
            cells.append(cell)
        rows.append(
            SectionEntryRow(
                horse_id=entry.horse.kra_horse_id,
                horse_number=entry.horse_number,
                horse_name=entry.horse.name_ko,
                finish_position=finish_label,
                finish_sort=finish_sort,
                cells=cells,
                closing_600=_closing_time(entry, "G3F", meet_code),
                closing_200=_closing_time(entry, "G1F", meet_code),
                finish_time_ms=entry.result.finish_time_ms if entry.result is not None else None,
                finish_margin=(entry.result.margin_text or "") if entry.result is not None else "",
            )
        )
    rows.sort(key=lambda row: (row.finish_sort, row.horse_number))
    return rows


def _section_cell(
    position_value: int | None,
    segment_time_ms: int | None,
    cumulative_time_ms: int | None,
    *,
    position_inferred: bool = False,
    same_checkpoint: bool = False,
) -> SectionCell:
    position = "—"
    if position_value is not None:
        position, _, _ = format_finish_position(position_value)
    return SectionCell(
        position=position,
        segment_time=(
            "동일 지점" if same_checkpoint else format_race_time(segment_time_ms)
        ),
        cumulative_time=format_race_time(cumulative_time_ms),
        sort_position=position_value if position_value is not None else 999,
        position_inferred=position_inferred and position_value is not None,
    )


def _derived_section_positions(
    entries: list[RaceEntry],
    columns: list[SectionColumn],
    *,
    meet_code: int,
) -> dict[str, dict[int, int]]:
    cumulative_by_horse = {
        entry.horse_number: _entry_cumulative_times(entry, meet_code=meet_code)
        for entry in entries
    }
    positions: dict[str, dict[int, int]] = {}
    for column in columns:
        if column.code == FINISH_LABEL:
            continue
        timed_horses = sorted(
            (
                (horse_number, value)
                for horse_number, cumulative in cumulative_by_horse.items()
                if (value := _column_time(cumulative, column)) is not None
            ),
            key=lambda item: (item[1], item[0]),
        )
        rank_by_time: dict[int, int] = {}
        for index, (_horse_number, elapsed_ms) in enumerate(timed_horses, start=1):
            rank_by_time.setdefault(elapsed_ms, index)
        positions[column.code] = {
            horse_number: rank_by_time[elapsed_ms]
            for horse_number, elapsed_ms in timed_horses
        }
    return positions


def _column_time(cumulative: dict[str, int], column: SectionColumn) -> int | None:
    return next((cumulative[code] for code in column.codes if code in cumulative), None)


def _entry_cumulative_times(entry: RaceEntry, *, meet_code: int) -> dict[str, int]:
    sections = _effective_sections(entry)
    raw_times = {}
    time_bases = {}
    for section in sections:
        if section.time_basis == "segment":
            continue
        cumulative_ms = getattr(section, "cumulative_time_ms", None)
        value = cumulative_ms if cumulative_ms is not None else section.elapsed_time_ms
        if value is not None:
            raw_times[section.section_code] = value
            time_bases[section.section_code] = (
                "cumulative" if cumulative_ms is not None else section.time_basis
            )
    finish_time_ms = entry.result.finish_time_ms if entry.result is not None else None
    cumulative = derive_section_cumulative_times(
        raw_times,
        finish_time_ms=finish_time_ms,
        meet_code=meet_code,
        time_bases=time_bases,
    )
    if finish_time_ms is not None:
        cumulative[FINISH_LABEL] = finish_time_ms
    return cumulative


def derive_section_cumulative_times(
    raw_times: dict[str, int],
    *,
    finish_time_ms: int | None,
    meet_code: int,
    time_bases: dict[str, str | None] | None = None,
) -> dict[str, int]:
    """Normalize checkpoint and closing-window times to elapsed time from START."""
    g3f = raw_times.get("G3F")
    g1f = raw_times.get("G1F")
    closing_window_times = meet_code == 2 or (
        g3f is not None and g1f is not None and g3f > g1f
    ) or (
        finish_time_ms is not None
        and g1f is not None
        and g1f < finish_time_ms / 2
    )
    cumulative: dict[str, int] = {}
    for code, raw_time_ms in raw_times.items():
        basis = (time_bases or {}).get(code)
        is_closing = basis == "closing" or (
            basis is None and closing_window_times and _is_goal_furlong(code)
        )
        if is_closing:
            if finish_time_ms is not None and finish_time_ms >= raw_time_ms:
                cumulative[code] = finish_time_ms - raw_time_ms
            continue
        cumulative[code] = raw_time_ms
    return cumulative


def _closing_time(entry: RaceEntry, code: str, meet_code: int) -> str:
    section = next((s for s in _effective_sections(entry) if s.section_code == code), None)
    if section is None or section.elapsed_time_ms is None:
        return "—"
    if getattr(section, "closing_time_ms", None) is not None:
        return format_race_time(section.closing_time_ms)
    if section.time_basis == "closing" or (section.time_basis is None and meet_code == 2):
        return format_race_time(section.elapsed_time_ms)
    cumulative = _entry_cumulative_times(entry, meet_code=meet_code)
    if "FIN" in cumulative and code in cumulative and cumulative["FIN"] >= cumulative[code]:
        return format_race_time(cumulative["FIN"] - cumulative[code])
    return "—"


def _is_goal_furlong(code: str) -> bool:
    return code.startswith("G") and code.endswith("F") and code[1:-1].isdigit()

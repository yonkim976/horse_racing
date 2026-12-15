from __future__ import annotations

import re
from datetime import UTC, date, datetime
from math import isfinite
from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")

GENERIC_RACE_NAMES = {"", "일반", "일반경주"}
_STAKES_GRADE = re.compile(r"\((?:G|Grade)\s*([123])\)", re.I)

# KRA recent starts group 93 (출발제외) and 94 (경주제외) under 출전제외.
# See docs/LABEL_POLICY_AUDIT.md §4 for the source result/remark pairs.
SPECIAL_FINISH_LABELS = {
    91: "실격",
    92: "주행중지",
    93: "출전제외",
    94: "출전제외",
    95: "출전취소",
    96: "주행중지",
    98: "경주불성립",
    99: "경주취소",
}
FINISH_REMARK_LABELS = {
    "실격": "실격",
    "중지": "주행중지",
    "주행중지": "주행중지",
    "제외": "출전제외",
    "출전제외": "출전제외",
    "출발제외": "출전제외",
    "경주제외": "경주제외",
    "취소": "출전취소",
    "출전취소": "출전취소",
    "출발취소": "출전취소",
    "경주취소": "경주취소",
    "경주불성립": "경주불성립",
    "불성립": "경주불성립",
    "경주무효": "경주무효",
}
_FINISH_REMARK_ZERO_PREFIX = re.compile(r"^0(?:\.0+)?(?=[가-힣])")

DIVIDEND_LABELS = {
    "WIN": "단승",
    "PLC": "연승",
    "QNL": "복승",
    "EXA": "쌍승",
    "QLA": "복연승",
    "QPL": "복연승",
    # API301 stores TRI as ordered nP3 combinations and TLA as unordered nC3.
    "TRI": "삼쌍승",
    "TLA": "삼복승",
}

MAX_NORMAL_FINISH = 89


def as_seoul_datetime(timestamp: datetime) -> datetime:
    # SQLite returns its server-generated UTC timestamps without a timezone.
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(SEOUL)


def format_clock(epoch_ms: int | None) -> str:
    if epoch_ms is None:
        return "미정"
    return datetime.fromtimestamp(epoch_ms / 1000, tz=SEOUL).strftime("%H:%M")


def format_race_time(milliseconds: int | None) -> str:
    if milliseconds is None:
        return "—"
    minutes, remaining = divmod(milliseconds, 60_000)
    seconds = remaining / 1000
    return f"{minutes}:{seconds:04.1f}" if minutes else f"{seconds:.1f}초"


def format_distance_seconds(seconds: float | int | None) -> str:
    """Format distance-page timing at centisecond precision as seconds or m:ss.xx."""
    if seconds is None:
        return "—"
    value = float(seconds)
    if not isfinite(value):
        return "—"
    rounded = f"{value:.2f}"
    if value < 0:
        return rounded
    whole, fraction = rounded.split(".", 1)
    total_centiseconds = int(whole) * 100 + int(fraction)
    minutes, remainder = divmod(total_centiseconds, 6000)
    second, centiseconds = divmod(remainder, 100)
    if minutes:
        return f"{minutes}:{second:02d}.{centiseconds:02d}"
    return f"{second}.{centiseconds:02d}"


def format_odds(value: float | None) -> str:
    return f"{value:g}배" if value is not None else "—"


def format_money(value: int | None) -> str:
    return f"{value:,}원" if value is not None else "—"


def format_margin(value: str | None, *, missing: str = "—") -> str:
    cleaned = (value or "").strip()
    if cleaned in {"", "-", "‐", "–", "—"}:
        return missing
    return cleaned


def format_rating(value: float | int | None) -> str:
    if value is None or value == 0:
        return "—"
    return f"{value:g}"


def age_years(birth_date: date | None, as_of: date) -> int | None:
    if birth_date is None:
        return None
    years = as_of.year - birth_date.year
    if (as_of.month, as_of.day) < (birth_date.month, birth_date.day):
        years -= 1
    return max(years, 0)


def format_age(birth_date: date | None, as_of: date) -> str:
    years = age_years(birth_date, as_of)
    return f"{years}세" if years is not None else "—"


def today_seoul() -> date:
    return datetime.now(tz=SEOUL).date()


def now_seoul_ms() -> int:
    return int(datetime.now(tz=SEOUL).timestamp() * 1000)


def display_race_title(grade: str | None, race_name: str | None) -> str:
    name = (race_name or "").strip()
    label = (grade or "").strip()
    if name and name not in GENERIC_RACE_NAMES:
        return name
    if label:
        return label
    return "일반경주"


def stakes_grade(race_name: str | None) -> str | None:
    """Extract a group grade such as G1 from the race name, when present."""
    match = _STAKES_GRADE.search(race_name or "")
    return f"G{match.group(1)}" if match else None


def is_non_starter(label: str, *, scratched: bool) -> bool:
    """Resolve the displayed result even if a legacy scratch flag disagrees."""
    ruling = label.rsplit(" · ", 1)[-1]
    if ruling in {"실격", "주행중지"}:
        return False
    return scratched or ruling in {"출전제외", "출전취소", "경주제외", "취소"}


def finish_ruling(rank_remark: str | None, margin_text: str | None) -> str | None:
    """Text imports may prefix the ruling with a zero time and append empty splits."""
    for value in (rank_remark, margin_text):
        remark = _FINISH_REMARK_ZERO_PREFIX.sub("", "".join((value or "").split()).rstrip("-"))
        if ruling := FINISH_REMARK_LABELS.get(remark):
            return ruling
    return None


def format_finish_position(
    position: int | None,
    *,
    scratched: bool = False,
    disqualified: bool = False,
    rank_remark: str | None = None,
    margin_text: str | None = None,
    show_code: bool = False,
) -> tuple[str, int, bool]:
    """Return display label, sort key, and whether this is a non-finishing outcome."""

    ruling = finish_ruling(rank_remark, margin_text)
    if ruling is None and disqualified:
        ruling = "실격"
    if position is not None and position > MAX_NORMAL_FINISH:
        ruling = ruling or SPECIAL_FINISH_LABELS.get(position, "특수")
        return f"{position} · {ruling}" if show_code else ruling, 1_000 + position, True
    if ruling:
        return ruling, 2_000, True
    if scratched:
        return "취소", 2_000, True
    if position is None:
        return "—", 999, False
    return f"{position}위", position, False


def dividend_label(bet_type: str) -> str:
    return DIVIDEND_LABELS.get(bet_type, bet_type)


def group_dates_by_month(dates: list[date]) -> list[tuple[str, list[date]]]:
    groups: list[tuple[str, list[date]]] = []
    current_key = ""
    bucket: list[date] = []
    for item in dates:
        key = f"{item.year}년 {item.month}월"
        if key != current_key:
            if bucket:
                groups.append((current_key, bucket))
            current_key = key
            bucket = [item]
        else:
            bucket.append(item)
    if bucket:
        groups.append((current_key, bucket))
    return groups


def adjacent_dates(dates: list[date], selected: date | None) -> tuple[date | None, date | None]:
    """Return (older, newer) neighbors. `dates` is newest-first."""

    if selected is None or selected not in dates:
        return None, None
    index = dates.index(selected)
    newer = dates[index - 1] if index > 0 else None
    older = dates[index + 1] if index + 1 < len(dates) else None
    return older, newer


def page_window(current: int, total: int, span: int = 2) -> list[int]:
    """Page numbers to render; 0 is an ellipsis marker."""

    if total <= 1:
        return [1] if total == 1 else []
    pages = {1, total, current}
    for offset in range(1, span + 1):
        pages.add(current - offset)
        pages.add(current + offset)
    ordered = [page for page in sorted(pages) if 1 <= page <= total]
    window: list[int] = []
    previous = 0
    for page in ordered:
        if previous and page - previous > 1:
            window.append(0)
        window.append(page)
        previous = page
    return window

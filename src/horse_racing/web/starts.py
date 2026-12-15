"""Shared actual-start filter for the public race and directory views."""

from sqlalchemy import case, false, func, or_, true

from horse_racing.db.models import RaceEntry, RaceResult
from horse_racing.web.formatting import (
    FINISH_REMARK_LABELS,
    MAX_NORMAL_FINISH,
    SPECIAL_FINISH_LABELS,
)

_STARTED = {"주행중지", "실격"}
_STARTED_CODES = tuple(k for k, v in SPECIAL_FINISH_LABELS.items() if v in _STARTED)
_STARTED_TEXT = tuple(k for k, v in FINISH_REMARK_LABELS.items() if v in _STARTED)
_EXCLUDED_TEXT = tuple(k for k, v in FINISH_REMARK_LABELS.items() if v not in _STARTED)


def actual_start_clause(*, max_finish: int = MAX_NORMAL_FINISH, allow_time_only: bool = False):
    """Use explicit rulings before numeric codes for imported stops and DQs.

    The caller supplies the race status and date window. Filtering must happen
    before ranking or limiting recent starts so a non-starter never takes a slot.
    """
    position = RaceResult.finish_position
    rank = func.replace(RaceResult.rank_remark, " ", "")
    margin = func.trim(func.replace(RaceResult.margin_text, " ", ""), "0.-")
    normal = position.between(1, max_finish)
    if allow_time_only:
        normal = or_(normal, position.is_(None) & (RaceResult.finish_time_ms > 0))
    return case(
        (position.in_((98, 99)), false()),
        (rank.in_(_EXCLUDED_TEXT), false()),
        (rank.in_(_STARTED_TEXT), true()),
        (margin.in_(_EXCLUDED_TEXT), false()),
        (margin.in_(_STARTED_TEXT), true()),
        (RaceResult.disqualified.is_(True), true()),
        (RaceEntry.scratched.is_(True), false()),
        else_=or_(normal, position.in_(_STARTED_CODES)),
    )

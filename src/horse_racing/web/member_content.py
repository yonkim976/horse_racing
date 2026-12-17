"""Validate the independent public, member, and race-state handoff documents."""

import argparse
import json
import re
from datetime import date, datetime, time
from pathlib import Path
from typing import Annotated, Literal, Self
from unicodedata import normalize
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

MAX_CONTENT_BYTES = 256 * 1024
PACE_POINTS = ("early_200", "to_go_600", "to_go_400", "to_go_200", "finish")
_BET_TERMS = re.compile(
    r"승\s*식|단\s*승|[복쌍]\s*승|복\s*연\s*승|삼\s*[복쌍]\s*승"
    r"|마권\s*(?:추천|구매)|(?:추천|마번|적중)\s*조합|조합\s*(?:추천|확률)"
    r"|\b(?:quinella(?:_place)?|exacta|trio|trifecta)\b",
    re.IGNORECASE,
)
_BET_NUMBER_NOTATION = re.compile(
    r"(?<![\d.,/–-])\d{1,2}(?:(?:\s*번)?\s*[-–—→>+·;,/]\s*\d{1,2})+"
    r"(?!\d|\.\d)(?P<unit>\s*(?:착|위|초|m|kg|%))?",
    re.IGNORECASE,
)


def _parse_timestamp(value: str) -> datetime:
    if "T" not in value or not value.endswith("+09:00"):
        raise ValueError("시각은 날짜, T 및 UTC 오프셋 +09:00을 포함해 주세요.")
    return datetime.fromisoformat(value)


def _validate_timestamp(value: str) -> str:
    _parse_timestamp(value)
    return value


def _validate_date(value: str) -> str:
    date.fromisoformat(value)
    return value


def _validate_slug_date(value: str) -> str:
    date.fromisoformat(value[:10])
    return value


def _validate_analysis_copy(value: str) -> str:
    """Flag explicit betting notation in copy served from the beta edition."""
    normalized = normalize("NFKC", value)
    if _BET_TERMS.search(normalized) or any(
        match.group("unit") is None for match in _BET_NUMBER_NOTATION.finditer(normalized)
    ):
        raise ValueError("승식·마번 조합 표기 대신 전개, 기록과 변수를 설명해 주세요.")
    return value


Text = Annotated[str, Field(pattern=r"\S", max_length=4000)]
AnalysisCopy = Annotated[Text, AfterValidator(_validate_analysis_copy)]
Slug = Annotated[
    str,
    Field(pattern=r"^\d{4}-\d{2}-\d{2}-busan-(?:[1-9]|10)r$"),
    AfterValidator(_validate_slug_date),
]
Revision = Annotated[Text, Field(max_length=120)]
Number = Annotated[int, Field(ge=1, le=99)]
Timestamp = Annotated[str, AfterValidator(_validate_timestamp)]
RaceDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_validate_date)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Manuscript(_Record):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    slug: Slug
    revision: Revision
    preview_only: bool
    as_of: Timestamp


class _Race(_Record):
    race_date: RaceDate
    start_time: Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
    distance_m: Annotated[int, Field(gt=0)]
    grade: Text | None = None


class _Recommendation(_Record):
    number: Number
    name: Text


class _PaceStage(_Record):
    point: Literal["early_200", "to_go_600", "to_go_400", "to_go_200", "finish"]
    text: AnalysisCopy
    horses: Annotated[list[Number], Field(min_length=1, max_length=99)] | None = None

    @model_validator(mode="after")
    def _unique_horses(self) -> Self:
        if self.horses and len(set(self.horses)) != len(self.horses):
            raise ValueError("같은 지점에 마번을 한 번만 입력해 주세요.")
        return self


class _Pace(_Record):
    kind: Literal["projected", "measured"]
    stages: Annotated[list[_PaceStage], Field(min_length=1, max_length=len(PACE_POINTS))]

    @model_validator(mode="after")
    def _stage_order(self) -> Self:
        points = [stage.point for stage in self.stages]
        if points != [point for point in PACE_POINTS if point in points]:
            raise ValueError("전개 지점은 초반 200m부터 결승까지 중복 없이 순서대로 입력해 주세요.")
        return self


class _PublicContent(_Manuscript):
    kind: Literal["public"]
    race: _Race
    question: AnalysisCopy
    recommendations: Annotated[list[_Recommendation], Field(min_length=5, max_length=5)]
    pace: _Pace | None = None
    key_point: AnalysisCopy
    failure_condition: AnalysisCopy
    member_teaser: AnalysisCopy | None = None
    methodology: AnalysisCopy | None = None

    @model_validator(mode="after")
    def _validate_public_details(self) -> Self:
        if self.slug[:10] != self.race.race_date:
            raise ValueError("주소의 날짜를 경주일과 맞춰 주세요.")
        numbers = [horse.number for horse in self.recommendations]
        if numbers != sorted(set(numbers)):
            raise ValueError("추천 5두를 서로 다른 마번의 오름차순으로 입력해 주세요.")
        if self.pace and self.pace.kind == "measured":
            start = datetime.combine(
                date.fromisoformat(self.race.race_date),
                time.fromisoformat(self.race.start_time),
                tzinfo=ZoneInfo("Asia/Seoul"),
            )
            if _parse_timestamp(self.as_of) < start:
                raise ValueError("발주 전 기준 시각에는 실측 전개를 입력할 수 없습니다.")
        return self


class _RosterHorse(_Record):
    number: Number
    horse_id: Text


def _validate_roster(roster: list[_RosterHorse]) -> list[_RosterHorse]:
    numbers = {horse.number for horse in roster}
    horse_ids = {horse.horse_id for horse in roster}
    if len(numbers) != len(roster) or len(horse_ids) != len(roster):
        raise ValueError("출전마의 마번과 말 식별자는 각각 중복 없이 입력해 주세요.")
    return roster


Roster = Annotated[
    list[_RosterHorse], Field(min_length=1, max_length=99), AfterValidator(_validate_roster)
]


class _Change(_Record):
    item: AnalysisCopy
    before: AnalysisCopy
    after: AnalysisCopy
    reason: AnalysisCopy
    checked_at: Timestamp

    @model_validator(mode="after")
    def _actual_difference(self) -> Self:
        if self.before.strip() == self.after.strip():
            raise ValueError("수정 전후가 다를 때만 변경 항목을 입력해 주세요.")
        return self


class _MemberSections(_Record):
    judgment: AnalysisCopy | None = None
    pace_analysis: AnalysisCopy | None = None
    comparison: AnalysisCopy | None = None
    variables: AnalysisCopy | None = None
    changes: Annotated[list[_Change], Field(min_length=1)] | None = None


class _MemberMetric(_Record):
    label: AnalysisCopy
    kind: Literal["record_estimate", "pace_simulation"]
    value_pct: Annotated[float, Field(ge=0, le=100)]
    as_of: Timestamp
    source: Text


class _MemberContent(_Manuscript):
    kind: Literal["member"]
    status: Literal["ready", "unpublished"]
    roster: Roster
    sections: _MemberSections | None = None
    metrics: Annotated[list[_MemberMetric], Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def _validate_member_details(self) -> Self:
        if self.status == "unpublished":
            if self.sections is not None or self.metrics is not None:
                raise ValueError("미발행 원고에는 회원 섹션과 수치를 포함하지 마세요.")
            return self
        if self.sections is None or not self.sections.model_dump(exclude_none=True):
            raise ValueError("발행 준비 원고에는 확인된 회원 해설이 한 섹션 이상 필요합니다.")
        as_of = _parse_timestamp(self.as_of)
        if any(
            _parse_timestamp(change.checked_at) > as_of for change in self.sections.changes or ()
        ):
            raise ValueError("변경 확인 시각은 원고 기준 시각 이후일 수 없습니다.")
        if any(_parse_timestamp(metric.as_of) > as_of for metric in self.metrics or ()):
            raise ValueError("수치 기준 시각은 원고 기준 시각 이후일 수 없습니다.")
        return self


class _RaceState(_Record):
    slug: Slug
    revision: Revision
    roster: Roster
    ready: bool


def _validate(model: type[_Record], payload: object) -> dict:
    try:
        return model.model_validate(payload).model_dump(mode="json", exclude_unset=True)
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False, include_context=False)[0]
        field = ".".join(str(part) for part in first["loc"])
        raise ValueError(f"{field or '원고'}: {first['msg']}") from None


def validate_public_content(payload: object) -> dict:
    return _validate(_PublicContent, payload)


def validate_member_content(payload: object) -> dict:
    return _validate(_MemberContent, payload)


def validate_race_state(payload: object) -> dict:
    return _validate(_RaceState, payload)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON 객체 안에 중복 키가 있습니다.")
    return result


def read_json(path: Path) -> dict:
    """Apply the same input rules in the validator and the local reader."""
    with path.open("rb") as source:
        raw = source.read(MAX_CONTENT_BYTES + 1)
    if len(raw) > MAX_CONTENT_BYTES:
        raise ValueError("파일 크기는 256 KiB 이하여야 합니다.")
    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(payload, dict):
        raise ValueError("원고는 JSON 객체여야 합니다.")
    return payload


def main() -> None:
    validators = {
        "public": validate_public_content,
        "member": validate_member_content,
        "race-state": validate_race_state,
    }
    parser = argparse.ArgumentParser(description="마필로그 베타 원고 JSON 형식을 검사합니다.")
    parser.add_argument("kind", choices=validators)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        content = validators[args.kind](read_json(args.path))
    except (OSError, RecursionError, ValueError) as error:
        parser.exit(1, f"{args.path.name}: {error}\n")
    print(f"{args.path.name}: {content['slug']} {content['revision']} 검증 통과")


if __name__ == "__main__":
    main()

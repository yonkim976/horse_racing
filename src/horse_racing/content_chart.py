"""Structured copy for the published section-time comparison."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from horse_racing.content_fields import BodyText, Caption, Label, _Content, _Source, _StrictModel


class _Stat(_StrictModel):
    label: Label
    value: Label


class _Interval(_StrictModel):
    label: Label
    range: Label
    gap: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    highlight: bool = False


class _Chart(_StrictModel):
    title: Label
    caption: Caption
    max: Annotated[int, Field(gt=0, le=3600)]
    rows: Annotated[list[_Interval], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def check_scale(self) -> "_Chart":
        if any(row.gap > self.max for row in self.rows):
            raise ValueError("구간 차이가 차트 범위를 벗어났습니다.")
        return self


class _Section(_StrictModel):
    type: Literal["section"]
    heading: Label
    paragraphs: Annotated[list[BodyText], Field(min_length=1, max_length=20)]


class _Related(_StrictModel):
    label: Label
    url: Annotated[str, Field(pattern=r"^/racecourses/[a-z]+/distances/[0-9]{3,4}$")]


class ChartDocument(_Content):
    kind: Literal["note"]
    layout: Literal["section-chart"]
    slug: Literal["seoul-1200m-section-times"]
    date: Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
    topic: Label
    stat: _Stat
    chart: _Chart
    blocks: Annotated[list[_Section], Field(min_length=1, max_length=60)]
    sources: Annotated[list[_Source], Field(min_length=1, max_length=1)]
    related: _Related | None = None

    @model_validator(mode="after")
    def check_date(self) -> "ChartDocument":
        date.fromisoformat(self.date)
        return self

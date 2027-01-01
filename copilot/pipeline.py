"""Bounded, typed analytical pipelines over the existing CSV dataset contract."""

import math
import operator
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field, model_validator

from .analysis import MAX_COLUMNS, AnalysisError, Dataset, execute_plan, parse_dataset
from .models import AnalysisPlan, ColumnName, ColumnProfile, DatasetProfile, ResultRow, StrictModel

MAX_STEPS = 8


class FilterStep(StrictModel):
    operation: Literal["filter"]
    column: ColumnName
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte"]
    value: Annotated[str, Field(min_length=1, max_length=250)] | Annotated[float, Field(allow_inf_nan=False)]


class DeriveStep(StrictModel):
    operation: Literal["derive"]
    name: ColumnName
    operator: Literal["add", "subtract", "multiply", "divide"]
    left: ColumnName
    right: ColumnName

    @model_validator(mode="after")
    def clean_name(self):
        if not self.name.strip() or self.name.strip() != self.name:
            raise ValueError("Derived column names must be nonempty and trimmed")
        return self


class AggregateStep(AnalysisPlan):
    operation: Literal["aggregate"]


Step = Annotated[FilterStep | DeriveStep | AggregateStep, Field(discriminator="operation")]


class PipelinePlan(StrictModel):
    steps: Annotated[list[Step], Field(min_length=1, max_length=MAX_STEPS)]

    @model_validator(mode="after")
    def validate_order(self):
        if not isinstance(self.steps[-1], AggregateStep):
            raise ValueError("The pipeline must end with an aggregation")
        if any(isinstance(step, AggregateStep) for step in self.steps[:-1]):
            raise ValueError("Aggregation is allowed only as the final step")
        return self


class StepTrace(StrictModel):
    step: int
    operation: Literal["filter", "derive", "aggregate"]
    rows_before: int
    rows_after: int
    derived_column: str | None = None


class PipelineResult(StrictModel):
    plan: PipelinePlan
    input_rows: int
    analyzed_rows: int
    trace: list[StepTrace]
    results: list[ResultRow]


_COMPARE = {"eq": operator.eq, "ne": operator.ne, "gt": operator.gt,
            "gte": operator.ge, "lt": operator.lt, "lte": operator.le}
_ARITHMETIC = {"add": operator.add, "subtract": operator.sub,
               "multiply": operator.mul, "divide": operator.truediv}


def _column(kinds: dict[str, str], name: str) -> str:
    if name not in kinds:
        raise AnalysisError("Pipeline references an unknown column")
    return kinds[name]


def _filter(frame: pd.DataFrame, kinds: dict[str, str], step: FilterStep) -> pd.DataFrame:
    kind = _column(kinds, step.column)
    compare = _COMPARE[step.operator]
    values = frame[step.column]
    if kind == "text":
        if not isinstance(step.value, str) or step.operator not in ("eq", "ne"):
            raise AnalysisError("Text filters support only eq/ne with text values")
        mask = values.map(lambda v: v != "" and compare(v, step.value))
    else:
        if not isinstance(step.value, float):
            raise AnalysisError("Numeric filters require a numeric value")
        # Exclude missing rows even for 'ne'; never equate missing with a value.
        mask = values.map(lambda v: pd.notna(v) and compare(float(v), step.value))
    filtered = frame.loc[mask].copy()
    if filtered.empty:
        raise AnalysisError("Pipeline filter matched no rows")
    return filtered


def _derive(frame: pd.DataFrame, kinds: dict[str, str], step: DeriveStep) -> None:
    if step.name in kinds:
        raise AnalysisError("Derived column would overwrite an existing column")
    if len(kinds) >= MAX_COLUMNS:
        raise AnalysisError("Pipeline exceeds the column limit")
    if _column(kinds, step.left) != "numeric" or _column(kinds, step.right) != "numeric":
        raise AnalysisError("Derived arithmetic requires numeric columns")
    arithmetic = _ARITHMETIC[step.operator]
    result = []
    for left, right in zip(frame[step.left], frame[step.right], strict=True):
        if pd.isna(left) or pd.isna(right):
            raise AnalysisError("Derived arithmetic cannot use missing values")
        try:
            value = arithmetic(float(left), float(right))
        except (ZeroDivisionError, OverflowError) as exc:
            raise AnalysisError("Derived arithmetic is undefined or exceeds floating-point range") from exc
        if not math.isfinite(value):
            raise AnalysisError("Derived arithmetic exceeds floating-point range")
        result.append(value)
    frame[step.name] = result
    kinds[step.name] = "numeric"


def _profile(frame: pd.DataFrame, kinds: dict[str, str]) -> DatasetProfile:
    # Preserve inferred kinds even if filtering removes every nonmissing value.
    columns = [
        ColumnProfile(name=name, kind=kind,
                      missing=int(frame[name].isna().sum() if kind == "numeric"
                                  else frame[name].eq("").sum()))
        for name, kind in kinds.items()
    ]
    return DatasetProfile(rows=len(frame), columns=columns)


def execute_pipeline(csv_text: str, plan: PipelinePlan) -> PipelineResult:
    """Parse once, execute typed steps in order, and return a reproducible trace."""
    dataset = parse_dataset(csv_text)
    frame = dataset.frame.copy(deep=True)
    kinds = {column.name: column.kind for column in dataset.profile.columns}
    trace = []
    for index, step in enumerate(plan.steps, 1):
        before = len(frame)
        if isinstance(step, FilterStep):
            frame = _filter(frame, kinds, step)
        elif isinstance(step, DeriveStep):
            _derive(frame, kinds, step)
        else:
            analysis = AnalysisPlan(aggregation=step.aggregation, metric=step.metric, group_by=step.group_by)
            result = execute_plan(Dataset(frame, _profile(frame, kinds)), analysis)
            trace.append(StepTrace(step=index, operation="aggregate",
                                   rows_before=before, rows_after=len(result.results)))
            return PipelineResult(plan=plan, input_rows=dataset.profile.rows, analyzed_rows=before,
                                  trace=trace, results=result.results)
        trace.append(StepTrace(step=index, operation=step.operation, rows_before=before,
                               rows_after=len(frame), derived_column=step.name if isinstance(step, DeriveStep) else None))
    # Unreachable for a validated PipelinePlan.
    raise AnalysisError("Pipeline must end with aggregation")

"""Deterministic, explicitly scoped what-if analysis; never evaluate generated code."""

import math
from typing import Annotated

import pandas as pd
from pydantic import Field, model_validator

from .analysis import AnalysisError, Dataset, execute_plan
from .models import (
    AnalysisPlan, ColumnName, ColumnProfile, DatasetProfile, DatasetRequest,
    ResultRow, StrictModel,
)


class Scope(StrictModel):
    column: ColumnName
    equals: Annotated[str, Field(min_length=1, max_length=250)]


class Adjustment(StrictModel):
    column: ColumnName
    percent_change: Annotated[float, Field(ge=-100, le=1000, allow_inf_nan=False)]
    where: Scope | None = None


class Scenario(StrictModel):
    name: Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]*$")]
    adjustments: Annotated[list[Adjustment], Field(min_length=1, max_length=2)]

    @model_validator(mode="after")
    def unique_columns(self):
        if len({a.column for a in self.adjustments}) != len(self.adjustments):
            raise ValueError("adjust a factor at most once per scenario")
        return self


class ScenarioPlan(StrictModel):
    factors: Annotated[list[ColumnName], Field(min_length=1, max_length=2)]
    group_by: ColumnName | None = None
    scenarios: Annotated[list[Scenario], Field(min_length=1, max_length=5)]

    @model_validator(mode="after")
    def validate_references(self):
        if len(set(self.factors)) != len(self.factors):
            raise ValueError("factors must be distinct")
        names = [s.name.strip().casefold() for s in self.scenarios]
        if len(set(names)) != len(names) or "baseline" in names:
            raise ValueError("scenario names must be distinct and not 'baseline'")
        for scenario in self.scenarios:
            if any(a.column not in self.factors for a in scenario.adjustments):
                raise ValueError("adjustments must target a metric factor")
        return self


class ScenarioRequest(DatasetRequest):
    plan: ScenarioPlan


class AdjustmentResult(StrictModel):
    adjustment: Adjustment
    matched_rows: int


class ComparisonRow(StrictModel):
    group: str | None
    baseline: float
    alternative: float
    absolute_change: float
    percent_change: float | None
    rows: int


class ScenarioComparison(StrictModel):
    name: str
    applied_adjustments: list[AdjustmentResult]
    results: list[ComparisonRow]


class ScenarioResult(StrictModel):
    plan: ScenarioPlan
    rows_used: int
    baseline: list[ResultRow]
    scenarios: list[ScenarioComparison]


def finite(value: float) -> float:
    if not math.isfinite(value):
        raise AnalysisError("Scenario arithmetic exceeds floating-point range")
    return value


def _factor_values(dataset: Dataset, plan: ScenarioPlan) -> dict[str, list[float]]:
    kinds = {column.name: column.kind for column in dataset.profile.columns}
    factors = {}
    for name in plan.factors:
        if kinds.get(name) != "numeric":
            raise AnalysisError("Scenario factors must be existing numeric columns")
        series = dataset.frame[name]
        # Missing values cannot be imputed silently for a like-for-like comparison.
        if series.isna().any():
            raise AnalysisError("Scenario factors cannot contain missing values")
        factors[name] = [float(value) for value in series]
    if plan.group_by is not None and kinds.get(plan.group_by) != "text":
        raise AnalysisError("Scenario group-by must be an existing text column")
    return factors


def _aggregate(dataset: Dataset, plan: ScenarioPlan, factors: dict[str, list[float]]) -> list[ResultRow]:
    # The internal derived column never conflicts with a user-supplied group name.
    metric = "__scenario_metric"
    if plan.group_by == metric:
        metric += "_value"
    values = [finite(math.prod(row)) for row in zip(*(factors[name] for name in plan.factors), strict=True)]
    frame = pd.DataFrame({metric: values})
    columns = [ColumnProfile(name=metric, kind="numeric", missing=0)]
    if plan.group_by is not None:
        frame[plan.group_by] = dataset.frame[plan.group_by].tolist()
        columns.append(next(c for c in dataset.profile.columns if c.name == plan.group_by))
    derived = Dataset(frame, DatasetProfile(rows=dataset.profile.rows, columns=columns))
    return execute_plan(derived, AnalysisPlan(aggregation="sum", metric=metric, group_by=plan.group_by)).results


def _apply(dataset: Dataset, factors: dict[str, list[float]], adjustment: Adjustment) -> AdjustmentResult:
    if adjustment.where is None:
        selected = [True] * dataset.profile.rows
    else:
        scope = adjustment.where
        if not any(c.name == scope.column and c.kind == "text" for c in dataset.profile.columns):
            raise AnalysisError("Adjustment scope must use an existing text column")
        # Match the original categorical values, never derived or mutated data.
        selected = dataset.frame[scope.column].eq(scope.equals).tolist()
    matched = sum(selected)
    if matched == 0:
        raise AnalysisError("Adjustment scope matches no rows")
    multiplier = 1 + adjustment.percent_change / 100
    factors[adjustment.column] = [
        finite(value * multiplier) if match else value
        for value, match in zip(factors[adjustment.column], selected, strict=True)
    ]
    return AdjustmentResult(adjustment=adjustment, matched_rows=matched)


def execute_scenarios(dataset: Dataset, plan: ScenarioPlan) -> ScenarioResult:
    original = _factor_values(dataset, plan)
    baseline = _aggregate(dataset, plan, original)
    comparisons = []
    for scenario in plan.scenarios:
        # Each alternative starts from an independent copy of the same baseline.
        factors = {name: values.copy() for name, values in original.items()}
        applied = [_apply(dataset, factors, adjustment) for adjustment in scenario.adjustments]
        alternative = _aggregate(dataset, plan, factors)
        rows = []
        for before, after in zip(baseline, alternative, strict=True):
            if before.group != after.group or before.rows != after.rows:
                raise RuntimeError("Scenario comparison changed the baseline row population")
            delta = finite(float(after.value) - float(before.value))
            # Percent changes against a zero baseline are undefined, not zero or infinity.
            percent = None if before.value == 0 else finite(delta / float(before.value) * 100)
            rows.append(ComparisonRow(group=before.group, baseline=float(before.value),
                                      alternative=float(after.value), absolute_change=delta,
                                      percent_change=percent, rows=before.rows))
        comparisons.append(ScenarioComparison(name=scenario.name, applied_adjustments=applied, results=rows))
    return ScenarioResult(plan=plan, rows_used=dataset.profile.rows, baseline=baseline, scenarios=comparisons)

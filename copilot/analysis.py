"""Parse small CSV datasets and execute a restricted aggregation plan."""

import csv
import io
import math
from dataclasses import dataclass

import pandas as pd

from .models import AnalysisPlan, AnalysisResult, ColumnProfile, DatasetProfile, ResultRow

MAX_ROWS = 10_000
MAX_COLUMNS = 30
MAX_GROUPS = 50
MAX_CSV_CHARS = 250_000


class AnalysisError(ValueError):
    """Invalid input or an unsupported analysis; safe to show to the caller."""


@dataclass
class Dataset:
    frame: pd.DataFrame
    profile: DatasetProfile


def parse_dataset(csv_text: str) -> Dataset:
    if len(csv_text) > MAX_CSV_CHARS:
        raise AnalysisError("CSV exceeds the size limit")
    reader = csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        header = next(reader, None)
        if not header:
            raise AnalysisError("CSV must have a header")
        names = [name.strip() for name in header]
        if len(names) > MAX_COLUMNS or any(not name or len(name) > 80 for name in names):
            raise AnalysisError("CSV must contain 1–30 named columns (max 80 characters)")
        if len(set(names)) != len(names):
            raise AnalysisError("Duplicate column names are not allowed")
        rows = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(names):
                raise AnalysisError("Every CSV row must match the header length")
            if len(rows) >= MAX_ROWS:
                raise AnalysisError("CSV exceeds the row limit")
            rows.append([value.strip() for value in row])
    except csv.Error as exc:
        raise AnalysisError("Malformed CSV") from exc
    if not rows:
        raise AnalysisError("CSV must contain at least one data row")

    frame = pd.DataFrame(rows, columns=names)
    profiles = []
    for name in names:
        nonempty = frame[name].ne("")
        numbers = pd.to_numeric(frame[name].where(nonempty), errors="coerce")
        numeric = bool(nonempty.any() and numbers[nonempty].notna().all())
        if numeric:
            numeric = bool(numbers[nonempty].map(math.isfinite).all())
        profiles.append(ColumnProfile(name=name, kind="numeric" if numeric else "text",
                                      missing=int((~nonempty).sum())))
        if numeric:
            frame[name] = numbers
    return Dataset(frame, DatasetProfile(rows=len(rows), columns=profiles))


def execute_plan(dataset: Dataset, plan: AnalysisPlan) -> AnalysisResult:
    columns = {column.name: column for column in dataset.profile.columns}
    if plan.metric is not None:
        if plan.metric not in columns:
            raise AnalysisError("Unknown metric column")
        if columns[plan.metric].kind != "numeric":
            raise AnalysisError("Metric must be a numeric column")
    if plan.group_by is not None:
        if plan.group_by not in columns:
            raise AnalysisError("Unknown group-by column")
        if columns[plan.group_by].kind != "text":
            raise AnalysisError("Group-by column must be text")
        if dataset.frame[plan.group_by].eq("").any():
            raise AnalysisError("Group-by column contains missing values")
        if dataset.frame[plan.group_by].nunique() > MAX_GROUPS:
            raise AnalysisError("Too many groups (limit 50)")
        groups = dataset.frame.groupby(plan.group_by, sort=True)
    else:
        groups = [(None, dataset.frame)]

    results = []
    for group, part in groups:
        if plan.aggregation == "count":
            value = valid = len(part)
        else:
            series = part[plan.metric].dropna()
            valid = len(series)
            if not valid:
                raise AnalysisError("A group has no numeric values for this metric")
            # Python float operations avoid fixed-width integer overflow in Pandas sums.
            values = [float(value) for value in series]
            try:
                if plan.aggregation == "sum":
                    value = math.fsum(values)
                elif plan.aggregation == "mean":
                    value = math.fsum(number / valid for number in values)
                elif plan.aggregation == "min":
                    value = min(values)
                else:
                    value = max(values)
            except (OverflowError, ValueError) as exc:
                raise AnalysisError("Numeric aggregation exceeds floating-point range") from exc
            if not math.isfinite(value):
                raise AnalysisError("Numeric aggregation exceeds floating-point range")
        results.append(ResultRow(group=group, value=value, rows=len(part), valid_values=valid))
    return AnalysisResult(plan=plan, rows_used=dataset.profile.rows, results=results)

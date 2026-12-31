from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ColumnName = Annotated[str, Field(min_length=1, max_length=80)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AnalysisPlan(StrictModel):
    aggregation: Literal["count", "sum", "mean", "min", "max"]
    metric: ColumnName | None = None
    group_by: ColumnName | None = None

    @model_validator(mode="after")
    def validate_metric(self):
        if self.aggregation == "count" and self.metric is not None:
            raise ValueError("count counts rows; metric must be null")
        if self.aggregation != "count" and self.metric is None:
            raise ValueError("a metric is required for numeric aggregations")
        return self


class DatasetRequest(StrictModel):
    csv_text: Annotated[str, Field(min_length=1, max_length=250_000)]


class AnalyzeRequest(DatasetRequest):
    plan: AnalysisPlan


class AskRequest(DatasetRequest):
    question: Annotated[str, Field(min_length=1, max_length=1_000)]


class ColumnProfile(StrictModel):
    name: str
    kind: Literal["numeric", "text"]
    missing: int


class DatasetProfile(StrictModel):
    rows: int
    columns: list[ColumnProfile]


class ResultRow(StrictModel):
    group: str | None
    value: int | float
    rows: int
    valid_values: int


class AnalysisResult(StrictModel):
    plan: AnalysisPlan
    rows_used: int
    results: list[ResultRow]

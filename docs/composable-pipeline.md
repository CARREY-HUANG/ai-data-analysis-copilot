# Composable analytics — engineering learning report

AI-assisted portfolio implementation, 1 January 2027. This isolated core is based on merged v0.1.0, so it remains independent of the pending scenario-analysis PR. All examples are synthetic.

## Problem and design

A single grouped aggregate cannot express operations like deriving profit and margin, filtering eligible rows, then calculating regional profit. A typed, ordered intermediate representation (IR) makes each step inspectable and keeps execution deterministic. Unlike arbitrary generated Python or SQL, every operation is allowlisted, references are bound to available columns, and the computation never evaluates user-provided code.

- Up to eight steps, with exactly one terminal aggregate.
- Filter: numeric comparisons (`eq`, `ne`, `gt`, `gte`, `lt`, `lte`) and exact categorical `eq`/`ne`. Missing values do not match any filter, including inequality; an empty selection produces an explicit error.
- Derive: add, subtract, multiply or divide two numeric columns, rejecting existing names, unknown/forward references, text, missing operands, zero division and non-finite results.
- Aggregate: reuse the existing sum, count, mean, min and max engine with optional text grouping.
- Trace: each step records input/output row counts and derived column name (if relevant). The last trace step counts output groups; the result separately reports input and analyzed rows.
- Existing CSV bounds (10,000 rows, 30 columns and 250,000 characters) and 50-group limit still apply. New derived columns cannot exceed the column budget.

This approach uses Pydantic discriminated unions to validate operation-specific contracts, pandas to handle tabular data, and Python's explicit arithmetic functions. It keeps the original schema inference and aggregation semantics. A SQL-based approach may be better for large data, but would require a query engine, careful query restrictions and different storage; those are outside this bounded implementation.

## Walkthrough

1. `PipelinePlan.model_validate` checks the discriminated step types, field names, limits and terminal aggregate.
2. `execute_pipeline` parses the CSV once, copies the frame and builds a column-kind registry. Each step validates references against the registry as it exists at that moment. Derived columns become available only after successful creation.
3. `_filter` preserves nonmissing matching rows, and `_derive` computes row-level values using an explicit operator table. Arithmetic and resource errors fail the request instead of returning partial results.
4. The aggregate step reconstructs a profile from the filtered frame, keeping original inferred column types (even when only missing values remain) and calls the existing executor. The result includes the bounded plan and trace.

## Reproducible example

```sh
python -m examples.pipeline_demo
python -m unittest discover -s tests -v
```

Four synthetic rows: North revenue/cost 100/60 and 100/95; South 200/100 and 100/80. Derive profit, derive margin, filter strictly above 20%, sum profit by region. Expected results: North 40, South 100; four input rows, two analyzed, two groups. The 20% South row is excluded. No API key, external provider or network service is required.

## Verification

Python 3.12.16: original 26 tests passed, then 49 tests passed (23 new). Policy-risk cases exercised include unsupported operations, malformed/oversized plans, type mismatches, missing values, unsupported references, overflow, zero division, duplicate columns, empty filters and grouping bounds. No local test failed in the first full run. A pre-existing Starlette TestClient deprecation warning was observed; dependency migration was intentionally kept out of this PR.

## Scope and next integration

No HTTP or natural-language endpoint is added by this branch; it is a Python execution core with a runnable demo. No dependency or version changes are attempted until scenario PR #2 and this PR have reviewed merges. The core retains existing type inference (numeric-looking categories may be inferred numeric), float precision limits and in-memory dataset limits. Explicit schema controls, richer expressions, joins, evaluation fixtures, secured runtime, durable storage and live LLM integration remain future work.

## Interview practice

- Why choose a discriminated union over a free-form dictionary?
- Why reject a derived column that overwrites an input, and why is an operation's order significant?
- What is the distinction between schema validation and semantic validation using a live data schema?

Hands-on exercise: add a third synthetic region with a missing cost, then design a filter to select only rows with valid cost before division. Predict the result and explain why inequality filters do not match missing data. Compare the traces and write a regression test before reviewing the PR.

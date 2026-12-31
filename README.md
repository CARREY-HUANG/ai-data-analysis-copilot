# AI Data Analysis Copilot

A testable analytics service that turns an explicit or LLM-generated analysis plan into a deterministic result, and compares bounded what-if scenarios. The sample dataset is synthetic. This is an AI-assisted portfolio prototype, not a production analytics system or an employer project.

## Why this design?

LLMs are useful for interpreting natural language but unreliable as numerical calculators. Separating planning from computation lets Python calculate exact program-defined aggregates and lets the service inspect and reject invalid plans before it executes anything. Floating-point results are subject to normal numerical precision limits.

```mermaid
flowchart LR
    A[CSV] --> B[CSV validation and profiling]
    Q[Question] --> P[Optional LLM planner]
    B -->|column metadata only| P
    P --> V[Validated JSON plan]
    E[Explicit JSON plan] --> V
    B --> S[Deterministic executor]
    V --> S
    S --> R[Structured result with counts]
```

## Quick start

Requires Python 3.11 or newer. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install .
python -m examples.demo
python -m examples.scenario_demo
python -m unittest discover -s tests -v
uvicorn copilot.api:app --reload
```

Open <http://127.0.0.1:8000/docs> for interactive, documented API requests. The demo uses `examples/sales.csv`; it returns North revenue 330 and South revenue 264. No API key or network request is needed for the deterministic route or tests.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness |
| POST | `/profile` | Inspect column names, data types and missing values |
| POST | `/analyze` | Execute an explicit, validated plan |
| POST | `/ask` | Convert a question into a plan using a configured LLM, then execute it |
| POST | `/scenarios` | Execute an explicit, validated what-if plan against an unchanged baseline |

Example `POST /analyze` JSON body:

```json
{
  "csv_text": "region,revenue\nNorth,120\nSouth,90\nNorth,30\n",
  "plan": {"aggregation": "sum", "metric": "revenue", "group_by": "region"}
}
```

Expected results: `North: 150`, `South: 90`. Each result includes row count and number of non-missing values, and the response echoes the executed plan. Supported aggregations: row count, sum, mean, min and max. `group_by` is optional and must be a text column. Blank numeric values are excluded from numeric aggregates; a group with no numeric values is rejected. Mixed numeric/text columns are not silently coerced to numeric. Numeric-looking identifiers may be inferred as numeric; categorical type overrides are future work.

## What-if / scenario analysis (v0.2.0)

`POST /scenarios` computes a baseline and 1–5 independent alternative scenarios. Its metric is the sum of one numeric column or the sum of row-wise products of two numeric columns (for example, price × units). Optional grouping uses one existing text column. Each scenario applies at most two bounded percentage changes (-100% to +1000%); a change may match an original text-column value exactly. Changes apply only to matching rows. No generated SQL, Python or free-form formulas are evaluated.

Example JSON body using synthetic data:

```json
{
  "csv_text": "product,price,units\nA,10,100\nB,8,50\n",
  "plan": {
    "factors": ["price", "units"],
    "scenarios": [{
      "name": "Product A price and volume",
      "adjustments": [
        {"column": "price", "percent_change": 10, "where": {"column": "product", "equals": "A"}},
        {"column": "units", "percent_change": -5, "where": {"column": "product", "equals": "A"}}
      ]
    }]
  }
}
```

Baseline revenue is 1,400; the alternative is 1,445; the delta is +45 (approximately +3.21%). Product B is unchanged. The result echoes the plan, records matched row counts per adjustment, and returns baseline, alternative, absolute and percentage change for each group. Alternatives always start from the original dataset, not the preceding scenario. Percentage change is signed `(alternative - baseline) / baseline × 100`; it is `null` for a zero baseline. Missing/non-numeric metric values, invalid scopes, no matching rows, and non-finite arithmetic are rejected. Numeric-looking categorical IDs are still subject to the existing type inference limitation.

Run `python -m examples.scenario_demo` for a reproducible multi-scenario example. No LLM is required: scenario plans must currently be provided explicitly; the existing `/ask` endpoint still supports only ordinary aggregate plans. The calculated result is conditional on user-supplied assumptions. It is not a forecast, price-elasticity estimate, or causal model, and floating-point values are not suitable for exact financial settlement.

## Optional natural-language planner

Set three environment variables in your local shell. Never commit your token:

```sh
export COPILOT_LLM_BASE_URL='https://your-provider.example/v1'
export COPILOT_LLM_API_KEY='your-local-key'
export COPILOT_LLM_MODEL='your-model'
```

The provider must expose an OpenAI-compatible `/chat/completions` endpoint and support JSON-object responses. Send `/ask` the same `csv_text` along with a `question`, for example `Total revenue by region`. Only the question, column names, inferred types, row count and missing-value counts go to the provider, not dataset rows. Do not send sensitive questions or column names to an unapproved provider. Provider behavior is covered with an HTTP mock; no live provider has been tested. If the provider is not configured, `/ask` returns 503 while `/analyze` continues working.

## Validation and limitations

- CSV inputs are limited to 250,000 characters, 10,000 rows, 30 columns and 50 output groups. Duplicate headers, malformed rows, invalid columns and unsupported operations are rejected.
- Pydantic rejects unknown plan keys and unknown aggregation names. The model cannot execute generated SQL or arbitrary Python.
- Numerical aggregates use finite floating-point values; this prototype is not suitable for exact financial accounting without a decimal-based implementation.
- Ordinary analysis supports a single aggregate over one optional grouping column. Scenario analysis adds explicit scoped adjustments and a bounded derived product, but general analytical filters, joins, multi-stage plans, charts, multi-turn memory and causal analysis are not implemented. The LLM route may misunderstand a question, so the returned plan needs to be inspected.
- Local-only prototype: no authentication, persistence, network-level request limits, monitoring or deployed cloud environment. Do not expose it directly on the public internet.

## Project layout

```text
copilot/
  analysis.py        CSV ingestion, profiling, deterministic execution
  models.py          Request, plan and response contracts
  planner.py         Optional HTTP LLM adapter
  scenario.py        Validated deterministic what-if comparisons
  api.py             FastAPI routes and error mapping
examples/            Synthetic sample and runnable demo
tests/               Unit and API integration tests; mocked provider tests
docs/                Development report and learning notes
```

See [the first development report](docs/development-report.md), [scenario analysis development report](docs/scenario-analysis.md) and [maturity roadmap](docs/roadmap.md) for technical decisions, verification, limitations and learning exercises.

# Development report — v0.1.0

Date: 31 December 2026

## Goal and scope

Build a small portfolio analytics backend that demonstrates practical AI-assisted engineering: interpreting an analysis plan, profiling structured data, validating inputs, computing results, and testing behavior. It is an independent prototype built with AI assistance, not a commercial deployment.

## Technologies used

| Technology | Purpose |
| --- | --- |
| Python | Business logic and test runner |
| Pandas | Tabular data representation and column profiling |
| FastAPI | HTTP API and interactive OpenAPI documentation |
| Pydantic | Strict request and analysis-plan validation |
| HTTPX | Configurable LLM adapter and mocked HTTP testing |
| unittest | Deterministic unit and integration test suite |
| GitHub Actions | Proposed Python 3.11/3.12 CI workflow |

## Architecture and design decisions

- Separate the planner from the executor. The planner is replaceable; the executor implements only five allowlisted operations. This is intentionally smaller and easier to test than an unconstrained agent that writes Python or SQL.
- Treat the CSV as untrusted input. Validate shape, headers, size, missing values and column types before calculating any result. Reject unsupported operations rather than inventing answers.
- Keep the numeric computation outside the LLM. Echo the actual plan and valid observation counts so a user can audit results.
- Keep the demo runnable without API keys. The LLM adapter is optional, uses environment variables, and sends metadata rather than raw rows. Provider failures produce sanitized errors.

## Challenges and solutions

1. **Data quality and ambiguity.** CSV files can have duplicate headers, inconsistent rows and mixed numeric/text columns. The implementation uses strict CSV parsing plus explicit type inference and rejects ambiguous metrics. Missing numeric values are counted separately.
2. **Unsafe or malformed LLM output.** A prompt alone cannot enforce safety. The structured response must pass a strict Pydantic model and a second check against the actual dataset schema. No generated code is run.
3. **Numerical robustness.** Fixed-width integer sums can overflow and non-finite floats cannot be encoded as valid JSON. The executor uses finite checks and `math.fsum`, and rejects out-of-range aggregates. It still uses floating-point arithmetic, so exact currency calculations require a different numeric representation.
4. **Reproducible tests without credentials.** HTTPX mock transport covers provider requests, invalid responses and error handling. FastAPI's TestClient exercises real routes in-process. No live model was needed.

## Testing results

On Python 3.12, `python -m unittest discover -s tests -v` passed all 26 tests. The sample dataset produced 330 for North and 264 for South (total 594). The installed FastAPI/Starlette combination emitted a TestClient/HTTPX deprecation warning but did not fail. Cloud deployment, GitHub-hosted CI, model accuracy on live calls and concurrency/load testing are not yet verified.

## Next steps

1. Add a benchmark dataset of natural-language questions with expected plans and answers; report plan validity and numerical correctness separately.
2. Add filters, schema overrides and a read-only chart/report interface.
3. Add a live LLM integration after selecting a suitable provider, document observed errors and support human confirmation of generated plans.
4. Add a small frontend, authentication and real request-body limits before any public deployment.

## Interview practice

- Why use an LLM for planning rather than calculations? Explain how deterministic calculations and schema validation reduce hallucination risk.
- Why does the model not receive raw records? Discuss the privacy benefit and the trade-off in understanding the dataset.
- How do you handle missing values and invalid column names? Walk through the actual input validation and observation counts.
- How would you measure planner performance? Build a labeled benchmark and separately track valid plans, correct plans and correct numeric outputs.

### Your hands-on exercise

Without asking an AI assistant to implement it, extend the synthetic dataset with a new region. Predict the sum manually, execute the demo, and add a unit test with your expected result. Then read `execute_plan` and explain why the test would catch a bad calculation. Commit your changes only after you can describe the design and test independently.

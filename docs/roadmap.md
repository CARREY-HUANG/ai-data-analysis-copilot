# Maturity roadmap

Goal: a maintainable, demonstrable data analysis and decision-support application for synthetic or explicitly authorised datasets. Deliver small reviewed pull requests; the next phase depends on verified main-branch functionality. A more mature portfolio system is not the same as a production-certified, enterprise-grade platform.

| Stage | Acceptance criteria / definition of done |
|---|---|
| 1 — bounded analytics MVP | Merged v0.1.0: deterministic CSV profiling and restricted aggregations, optional structured planner, error responses, reproducible tests. Live provider and hosting not verified. |
| 2 — what-if comparisons | Proposed v0.2.0: independent alternatives, typed adjustments and scopes, reproducible baseline and delta, zero/overflow/missing-value handling, unit and API regression tests. Complete only after reviewed merge and checks. |
| 3 — composable analysis | Typed, ordered plans for filters, safe derived metrics and grouped aggregations; explicit schema/type overrides, row counts, inspectable intermediate results, resource budgets; no arbitrary code or SQL. Golden synthetic datasets and tested rejection cases. |
| 4 — evaluation and planner | Versioned fixture set with expected plans/results, semantic correctness and rejection metrics, reproducible baseline report; structured natural language plans, controlled provider calls with timeouts and sanitized errors. Live integration verified only with user-authorized configuration. Document limits of accuracy. |
| 5 — product workflow | Upload/validation, analysis history and reproducible export, clear assumptions/results and comparison view; data lifecycle, deletion and isolation boundaries. API and UI integration tests, accessible UX. |
| 6 — runtime and operations | Reproducible locked dependencies, non-root container, request/resource limits, authentication and authorization where exposed, configuration/secrets management, logs/correlation IDs, health checks and metrics. Run container and failure/recovery tests; deploy a private or synthetic-only demo only after approval. |
| 7 — readiness review | Documented architecture decisions, threat model, backup/deletion and recovery behavior where applicable, golden/negative fixtures with observed evaluation results, CI and measured bounded load test; reproducible demo and runbook. No unsupported performance or production claims. |

Do not mark a stage complete solely because its code exists on a branch. Record the merged commit, acceptance test evidence and residual limitations. New features need candidate review before they are eligible for CV claims. Prefer stable, explainable engineering over a feature count; no sensitive or employer datasets, real application information, or secrets in the public repository.

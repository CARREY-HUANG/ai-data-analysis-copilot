# Development report — deterministic scenario analysis (v0.2.0)

**AI-assisted implementation.** This is a portfolio prototype using only synthetic examples; it is not an employer project, a production system, or a predictive model.

## Problem and design

A simple aggregate answers "how much did we sell?" but not "what would the total be under these explicit price and volume changes?" Add bounded what-if comparisons without trusting an LLM to perform arithmetic, executing arbitrary code, or claiming causal effects. This supports a general decision-support use case and develops the data engineering and validation skills relevant to analytics-platform roles.

The API accepts one or two numeric factor names, an optional categorical grouping, and at most five named alternatives. An alternative applies a percentage change to each factor at most once and can restrict the affected rows using exact equality against an original text field. Each alternative starts from an unchanged baseline; the business assumption is explicit, rather than inferred from the data.

### Request-to-result flow

1. FastAPI parses the JSON; Pydantic rejects unknown keys, invalid references, duplicate names, unsupported changes and out-of-bounds lists.
2. The existing CSV parser enforces the resource limits and derives column profiles. The scenario validator requires present, fully numeric factors and a categorical group column.
3. Compute a row-level metric from one factor or the product of two factors. Reuse the existing bounded sum executor and its missing-group/group-limit checks.
4. For each alternative, copy only the numeric factor arrays. Match scopes against original categorical values, apply multipliers, then recompute the metric and sum on the same row population.
5. Calculate absolute and signed relative change, reject non-finite results, and represent zero-baseline percentage change as null. Return the plan, affected row counts and comparisons for inspection.

This narrow plan DSL is easier to audit than allowing arbitrary Python/pandas expressions. A more expressive pipeline will require typed operations and cost limits, not eval or untrusted code execution.

## Synthetic example

A: 100 units at 10 and 20 units at 5; B: 50 units at 8. Baseline total is 1,500. With A price +10%, units -5%, A's revenue scales by 1.10 × 0.95 = 1.045 while B is unchanged. Result: 1,549.50 (+49.50; +3.30%). The separate alternative with all units down 10% returns 1,350.00, not an adjustment of the first alternative.

```sh
python -m examples.scenario_demo
python -m unittest discover -s tests -v
```

## Verification and issue encountered

Local Python 3.12.16: original 26 tests passed before change; the expanded suite ran 43 tests successfully after the change. The new tests exercise scoped calculations, grouping, zero and negative baselines, independent alternatives, immutability, bounds and invalid plans, missing inputs, the internal metric-name collision, overflow, and HTTP behavior.

In the first test run, an expected-overflow assertion failed: 1e308 × 1.10 is still a finite Python float. The test was wrong, not the implementation. Corrected the case to 1.7e308 × 1.10 and added separate assertions for overflow in the comparison delta and relative change. Re-ran the entire suite and reproduced the expected demo totals. CI on the newly opened PR is independent of these local results; check both supported Python versions before merging.

## Remaining limits

- No arbitrary derived expressions, joins, general filters, scenario natural-language endpoint, statistical forecasting or causal estimates.
- Numeric CSV inference can misclassify numeric-looking categorical IDs; explicit type controls are future work.
- Python floats have rounding and representable-range limits; exact financial accounting needs an appropriate decimal contract.
- No live LLM test, authentication, durable storage, cloud deployment, monitoring or network-level rate limiting. The prototype is not ready for unrestricted public hosting.

## Interview / hands-on review

1. Why compute price × units per row before summing, instead of multiplying the sum of price by the sum of units?
2. Why should alternative scenarios recompute from the same immutable dataset? How do scoped changes and group alignment preserve comparability?
3. Why is a zero-baseline percent change undefined? Which arithmetic failure modes do the tests distinguish?

Run the demo. In a separate local test, add a third scenario changing B only; calculate the expected new total manually and assert the resulting value and matched row count. Explain why the two existing alternatives must be identical before and after the new scenario is added. Do not merge until you can explain the input contract, control flow and limitations.

Next milestone: validated multi-step analysis plans with bounded filters and typed derived metrics, canonical plan/evaluation fixtures, and regression tests; preserve the scenario endpoint and the original aggregate API.

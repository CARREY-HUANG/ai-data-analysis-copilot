import copy
import unittest

from pydantic import ValidationError

from copilot.analysis import AnalysisError
from copilot.pipeline import execute_pipeline, PipelinePlan
from examples.pipeline_demo import CSV, PLAN


def run(steps, csv=CSV):
    return execute_pipeline(csv, PipelinePlan.model_validate({"steps": steps}))


def aggregate(metric=None, aggregation="sum", group_by=None):
    return {"operation": "aggregate", "aggregation": aggregation, "metric": metric, "group_by": group_by}


def filter_step(column, op, value):
    return {"operation": "filter", "column": column, "operator": op, "value": value}


def derive(name, op, left, right):
    return {"operation": "derive", "name": name, "operator": op, "left": left, "right": right}


class PipelineTests(unittest.TestCase):
    def test_composable_margin_demo(self):
        result = run(PLAN["steps"])
        self.assertEqual([(x.group, x.value) for x in result.results], [("North", 40), ("South", 100)])
        self.assertEqual(result.input_rows, 4)
        self.assertEqual(result.analyzed_rows, 2)
        self.assertEqual([(x.rows_before, x.rows_after) for x in result.trace], [(4, 4), (4, 4), (4, 2), (2, 2)])
        self.assertEqual(result.trace[1].derived_column, "margin")

    def test_repeatable_no_mutation(self):
        plan = copy.deepcopy(PLAN)
        first = execute_pipeline(CSV, PipelinePlan.model_validate(plan))
        second = execute_pipeline(CSV, PipelinePlan.model_validate(plan))
        self.assertEqual(first, second)
        self.assertEqual(plan, PLAN)

    def test_numeric_comparison_operators(self):
        for op, value, count in [("eq", 100, 3), ("ne", 100, 1), ("gt", 100, 1),
                                 ("gte", 100, 4), ("lt", 200, 3), ("lte", 200, 4)]:
            with self.subTest(op=op):
                self.assertEqual(run([filter_step("revenue", op, value), aggregate(aggregation="count")]).results[0].value, count)

    def test_text_filter_operators_and_missing(self):
        csv = "region,revenue\nNorth,1\nSouth,2\n,3\n"
        for op, expected in [("eq", 1), ("ne", 2)]:
            with self.subTest(op=op):
                self.assertEqual(run([filter_step("region", op, "North"), aggregate("revenue")], csv).results[0].value, expected)

    def test_numeric_missing_is_excluded_even_for_not_equal(self):
        csv = "region,revenue\nA,10\nB,\nC,20\n"
        result = run([filter_step("revenue", "ne", 10), aggregate(aggregation="count")], csv)
        self.assertEqual(result.analyzed_rows, 1)

    def test_filter_before_derivation_removes_invalid_rows(self):
        steps = [filter_step("revenue", "gt", 0), derive("ratio", "divide", "cost", "revenue"), aggregate("ratio")]
        self.assertEqual(run(steps, "revenue,cost\n0,2\n10,5").results[0].value, 0.5)

    def test_arithmetic_operators(self):
        for op, expected in [("add", 12), ("subtract", 8), ("multiply", 20), ("divide", 5)]:
            with self.subTest(op=op):
                self.assertEqual(run([derive("c", op, "a", "b"), aggregate("c")], "a,b\n10,2").results[0].value, expected)

    def test_single_aggregate_matches_existing_engine(self):
        self.assertEqual(run([aggregate("revenue", group_by="region")]).results[0].value, 200)

    def test_invalid_operation_order(self):
        for steps in [[], [filter_step("region", "eq", "North")],
                      [aggregate("revenue"), aggregate("revenue")],
                      [filter_step("revenue", "gt", 1)] * 8 + [aggregate("revenue")]]:
            with self.subTest(steps=steps), self.assertRaises(ValidationError):
                run(steps)

    def test_unknown_operations_or_keys_rejected(self):
        for steps in [[{"operation": "execute", "code": "arbitrary"}],
                      [dict(filter_step("revenue", "gt", 1), code="arbitrary"), aggregate("revenue")],
                      [filter_step("revenue", "contains", "1"), aggregate("revenue")],
                      [derive("profit", "pow", "revenue", "cost"), aggregate("profit")]]:
            with self.subTest(steps=steps), self.assertRaises(ValidationError):
                run(steps)

    def test_invalid_literals_rejected(self):
        for bad in [True, float("inf"), float("nan"), [], {}]:
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                run([filter_step("revenue", "gt", bad), aggregate("revenue")])

    def test_unknown_and_forward_columns(self):
        for steps in [[filter_step("profit", "gt", 0), derive("profit", "subtract", "revenue", "cost"), aggregate("profit")],
                      [derive("profit", "subtract", "missing", "cost"), aggregate("profit")],
                      [aggregate("missing")]]:
            with self.subTest(steps=steps), self.assertRaises(AnalysisError):
                run(steps)

    def test_mismatched_comparison_types(self):
        for step in [filter_step("region", "gt", "North"), filter_step("region", "eq", 2),
                     filter_step("revenue", "eq", "100")]:
            with self.subTest(step=step), self.assertRaises(AnalysisError):
                run([step, aggregate("revenue")])

    def test_no_matching_rows(self):
        with self.assertRaisesRegex(AnalysisError, "matched no rows"):
            run([filter_step("region", "eq", "Other"), aggregate("revenue")])

    def test_derived_name_collision(self):
        for steps in [[derive("cost", "add", "revenue", "cost"), aggregate("cost")],
                      [derive("profit", "subtract", "revenue", "cost"), derive("profit", "add", "revenue", "cost"), aggregate("profit")]]:
            with self.subTest(steps=steps), self.assertRaisesRegex(AnalysisError, "overwrite"):
                run(steps)

    def test_column_budget(self):
        csv = ",".join(f"c{i}" for i in range(30)) + "\n" + ",".join("1" for _ in range(30))
        with self.assertRaisesRegex(AnalysisError, "column limit"):
            run([derive("extra", "add", "c0", "c1"), aggregate("extra")], csv)

    def test_invalid_derived_inputs(self):
        for csv in ["a,b\n1,0", "a,b\n1,2\n,3", "a,b\nword,2",
                    "a,b\n1e308,1e-308"]:
            with self.subTest(csv=csv), self.assertRaises(AnalysisError):
                run([derive("c", "divide", "a", "b"), aggregate("c")], csv)

    def test_multiplication_overflow(self):
        with self.assertRaisesRegex(AnalysisError, "floating-point"):
            run([derive("c", "multiply", "a", "b"), aggregate("c")], "a,b\n1e308,2")

    def test_aggregate_retains_group_limits(self):
        csv = "group,a\n" + "\n".join(f"G{i},1" for i in range(51))
        with self.assertRaisesRegex(AnalysisError, "Too many groups"):
            run([aggregate("a", group_by="group")], csv)

    def test_missing_group_not_silently_removed(self):
        with self.assertRaisesRegex(AnalysisError, "missing"):
            run([aggregate("a", group_by="group")], "group,a\nA,1\n,2")

    def test_aggregate_validates_count_contract(self):
        with self.assertRaises(ValidationError):
            run([aggregate("revenue", aggregation="count")])

    def test_missing_metric_group_after_filter(self):
        # Filtering must preserve numeric type even if remaining measurements are missing.
        with self.assertRaisesRegex(AnalysisError, "no numeric values"):
            run([filter_step("region", "eq", "A"), aggregate("value")], "region,value\nA,\nB,5")

    def test_derived_column_name_validation(self):
        for name in ["", " ", " padded"]:
            with self.subTest(name=name), self.assertRaises(ValidationError):
                run([derive(name, "add", "revenue", "cost"), aggregate("revenue")])

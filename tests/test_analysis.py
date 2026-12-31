import unittest
from pathlib import Path

from pydantic import ValidationError
from copilot.analysis import AnalysisError, execute_plan, parse_dataset
from copilot.models import AnalysisPlan

SAMPLE = (Path(__file__).parents[1] / "examples" / "sales.csv").read_text()


class AnalysisTests(unittest.TestCase):
    def test_profile(self):
        profile = parse_dataset(SAMPLE).profile
        self.assertEqual(profile.rows, 6)
        self.assertEqual([x.kind for x in profile.columns], ["text", "text", "numeric", "numeric"])

    def test_total(self):
        result = execute_plan(parse_dataset(SAMPLE), AnalysisPlan(aggregation="sum", metric="revenue"))
        self.assertEqual(result.results[0].value, 594)
        self.assertEqual(result.results[0].valid_values, 6)

    def test_group_sum(self):
        result = execute_plan(parse_dataset(SAMPLE), AnalysisPlan(aggregation="sum", metric="revenue", group_by="region"))
        self.assertEqual([(r.group, r.value) for r in result.results], [("North", 330), ("South", 264)])

    def test_missing_values(self):
        dataset = parse_dataset("region,revenue\nA,10\nA,\nA,30\n")
        result = execute_plan(dataset, AnalysisPlan(aggregation="mean", metric="revenue", group_by="region"))
        self.assertEqual(result.results[0].value, 20)
        self.assertEqual(result.results[0].rows, 3)
        self.assertEqual(result.results[0].valid_values, 2)

    def test_count_min_max(self):
        dataset = parse_dataset(SAMPLE)
        for aggregation, metric, expected in [("count", None, 6), ("min", "revenue", 24), ("max", "revenue", 180)]:
            with self.subTest(aggregation=aggregation):
                result = execute_plan(dataset, AnalysisPlan(aggregation=aggregation, metric=metric))
                self.assertEqual(result.results[0].value, expected)

    def test_malformed_csv(self):
        for csv_text in ["a,a\n1,2", "a,b\n1", "a,b\n", 'a,b\n"missing,1', "a,\n1,2"]:
            with self.subTest(csv_text=csv_text), self.assertRaises(AnalysisError):
                parse_dataset(csv_text)

    def test_csv_quotes_and_bom(self):
        dataset = parse_dataset('\ufeffregion,revenue\n"North, East",12\n')
        self.assertEqual(dataset.frame.iloc[0, 0], "North, East")
        self.assertEqual(dataset.profile.rows, 1)

    def test_invalid_metric_or_group(self):
        dataset = parse_dataset(SAMPLE)
        for plan in [AnalysisPlan(aggregation="sum", metric="missing"),
                     AnalysisPlan(aggregation="sum", metric="region"),
                     AnalysisPlan(aggregation="count", group_by="revenue"),
                     AnalysisPlan(aggregation="count", group_by="missing")]:
            with self.subTest(plan=plan), self.assertRaises(AnalysisError):
                execute_plan(dataset, plan)

    def test_non_numeric_values_not_silently_discarded(self):
        dataset = parse_dataset("revenue\n10\nunknown\n")
        self.assertEqual(dataset.profile.columns[0].kind, "text")
        with self.assertRaises(AnalysisError):
            execute_plan(dataset, AnalysisPlan(aggregation="sum", metric="revenue"))

    def test_non_finite_rejected_as_numeric(self):
        dataset = parse_dataset("revenue\ninf\n2\n")
        self.assertEqual(dataset.profile.columns[0].kind, "text")

    def test_overflow_rejected(self):
        with self.assertRaises(AnalysisError):
            execute_plan(parse_dataset("x\n1e308\n1e308\n"), AnalysisPlan(aggregation="sum", metric="x"))

    def test_empty_group_rejected(self):
        with self.assertRaises(AnalysisError):
            execute_plan(parse_dataset("group,revenue\nA,10\nB,\n"), AnalysisPlan(aggregation="sum", metric="revenue", group_by="group"))

    def test_group_limit(self):
        dataset = parse_dataset("region\n" + "\n".join(f"G{i}" for i in range(51)))
        with self.assertRaises(AnalysisError):
            execute_plan(dataset, AnalysisPlan(aggregation="count", group_by="region"))

    def test_plan_rejects_code_and_extra_keys(self):
        for data in [{"aggregation": "exec", "metric": "revenue"},
                     {"aggregation": "count", "code": "print(1)"},
                     {"aggregation": "mean"}, {"aggregation": "count", "metric": "units"}]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                AnalysisPlan.model_validate(data)

    def test_bounds(self):
        with self.assertRaises(AnalysisError):
            parse_dataset("x\n" + "1\n" * 10_001)
        with self.assertRaises(AnalysisError):
            parse_dataset(",".join(f"col{i}" for i in range(31)) + "\n1")

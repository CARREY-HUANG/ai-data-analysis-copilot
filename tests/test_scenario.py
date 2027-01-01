import copy
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from copilot.analysis import AnalysisError, parse_dataset
from copilot.api import app
from copilot.scenario import ScenarioPlan, execute_scenarios

CSV = "product,region,price,units\nA,North,10,100\nA,South,5,20\nB,North,8,50\n"
PLAN = {
    "factors": ["price", "units"],
    "scenarios": [
        {"name": "Price and volume", "adjustments": [
            {"column": "price", "percent_change": 10, "where": {"column": "product", "equals": "A"}},
            {"column": "units", "percent_change": -5, "where": {"column": "product", "equals": "A"}},
        ]},
        {"name": "All units down", "adjustments": [{"column": "units", "percent_change": -10}]},
    ],
}


def run(data=CSV, plan=PLAN):
    return execute_scenarios(parse_dataset(data), ScenarioPlan.model_validate(plan))


class ScenarioTests(unittest.TestCase):
    def test_scoped_price_and_volume(self):
        result = run()
        self.assertAlmostEqual(result.baseline[0].value, 1500)
        row = result.scenarios[0].results[0]
        self.assertAlmostEqual(row.alternative, 1549.5)
        self.assertAlmostEqual(row.absolute_change, 49.5)
        self.assertAlmostEqual(row.percent_change, 3.3)
        self.assertEqual(row.rows, 3)
        self.assertEqual([a.matched_rows for a in result.scenarios[0].applied_adjustments], [2, 2])

    def test_alternatives_independent_and_input_unchanged(self):
        dataset = parse_dataset(CSV)
        before = dataset.frame.copy(deep=True)
        result = execute_scenarios(dataset, ScenarioPlan.model_validate(PLAN))
        self.assertAlmostEqual(result.scenarios[1].results[0].alternative, 1350)
        self.assertTrue(dataset.frame.equals(before))

    def test_group_comparison(self):
        plan = dict(PLAN, group_by="region")
        result = run(plan=plan)
        rows = result.scenarios[0].results
        self.assertEqual([row.group for row in rows], ["North", "South"])
        self.assertAlmostEqual(rows[0].baseline, 1400)
        self.assertAlmostEqual(rows[0].alternative, 1445)
        self.assertAlmostEqual(rows[1].baseline, 100)
        self.assertAlmostEqual(rows[1].alternative, 104.5)

    def test_single_factor(self):
        plan = {"factors": ["units"], "scenarios": [
            {"name": "Zero out", "adjustments": [{"column": "units", "percent_change": -100}]}
        ]}
        row = run(plan=plan).scenarios[0].results[0]
        self.assertEqual(row.baseline, 170)
        self.assertEqual(row.alternative, 0)
        self.assertEqual(row.percent_change, -100)

    def test_zero_and_negative_baselines(self):
        plan = {"factors": ["x"], "scenarios": [
            {"name": "Double", "adjustments": [{"column": "x", "percent_change": 100}]}
        ]}
        self.assertIsNone(run("x\n0\n", plan).scenarios[0].results[0].percent_change)
        self.assertEqual(run("x\n-5\n", plan).scenarios[0].results[0].percent_change, 100)

    def test_unknown_text_missing_and_nonfinite_factors(self):
        for data in ["price,units\nword,2\n", "price,units\n1,2\n,3\n", "price,units\ninf,2", "price\n1"]:
            with self.subTest(data=data), self.assertRaises(AnalysisError):
                run(data)

    def test_scope_unknown_numeric_and_no_matches(self):
        for scope in [{"column": "unknown", "equals": "A"},
                      {"column": "price", "equals": "10"},
                      {"column": "product", "equals": "Z"}]:
            plan = copy.deepcopy(PLAN)
            plan["scenarios"][0]["adjustments"][0]["where"] = scope
            with self.subTest(scope=scope), self.assertRaises(AnalysisError):
                run(plan=plan)

    def test_missing_group_and_too_many_groups(self):
        with self.assertRaises(AnalysisError):
            run("product,region,price,units\nA,,1,1\nB,North,2,2", dict(PLAN, group_by="region"))
        data = "product,region,price,units\n" + "\n".join(f"A,G{i},1,1" for i in range(51))
        with self.assertRaises(AnalysisError):
            run(data, dict(PLAN, group_by="region"))

    def test_internal_metric_name_collision(self):
        data = "product,__scenario_metric,price,units\nA,G,2,10\nB,H,3,2"
        rows = run(data, dict(PLAN, group_by="__scenario_metric")).scenarios[0].results
        self.assertEqual([row.group for row in rows], ["G", "H"])

    def test_overflow_is_rejected(self):
        # Baseline multiplication overflows, or an adjustment overflows a factor.
        for data in ["product,price,units\nA,1e308,2", "product,price,units\nA,1.7e308,1"]:
            with self.subTest(data=data), self.assertRaisesRegex(AnalysisError, "floating-point range"):
                run(data)

    def test_derived_delta_overflow(self):
        p = {"factors": ["x"], "scenarios": [
            {"name": "Triple", "adjustments": [{"column": "x", "percent_change": 200, "where": {"column": "g", "equals": "A"}}]}
        ]}
        # Independent aggregates are finite (-7e307 and 1.3e308), but their difference overflows.
        data = "g,x\nB,-1.7e308\nA,5e307\nA,5e307\n"
        with self.assertRaisesRegex(AnalysisError, "Scenario arithmetic exceeds floating-point range"):
            run(data, p)

    def test_relative_change_overflow(self):
        p = {"factors": ["x"], "scenarios": [
            {"name": "Double", "adjustments": [{"column": "x", "percent_change": 100, "where": {"column": "g", "equals": "A"}}]}
        ]}
        with self.assertRaisesRegex(AnalysisError, "Scenario arithmetic exceeds floating-point range"):
            run("g,x\nA,1\nB,-1\nB,1e-308\n", p)

    def test_plan_rejects_unknown_fields_and_invalid_changes(self):
        for change in [-101, 1001, "10", True, float("inf"), float("nan")]:
            p = copy.deepcopy(PLAN)
            p["scenarios"][0]["adjustments"][0]["percent_change"] = change
            with self.subTest(change=change), self.assertRaises(ValidationError):
                ScenarioPlan.model_validate(p)
        p = copy.deepcopy(PLAN)
        p["scenarios"][0]["adjustments"][0]["code"] = "run arbitrary code"
        with self.assertRaises(ValidationError):
            ScenarioPlan.model_validate(p)

    def test_plan_rejects_duplicate_adjustment_unknown_factor_and_names(self):
        for p in [
            dict(PLAN, factors=["price", "price"]),
            dict(PLAN, scenarios=[dict(PLAN["scenarios"][0], name="Baseline")]),
            dict(PLAN, scenarios=[PLAN["scenarios"][0]] * 2),
            dict(PLAN, scenarios=[dict(PLAN["scenarios"][0], adjustments=[PLAN["scenarios"][0]["adjustments"][0]] * 2)]),
            dict(PLAN, factors=["price"]),
            dict(PLAN, scenarios=[dict(PLAN["scenarios"][0], name=f"S{i}") for i in range(6)]),
        ]:
            with self.subTest(plan=p), self.assertRaises(ValidationError):
                ScenarioPlan.model_validate(p)


class ScenarioApiTests(unittest.TestCase):
    def test_http_and_schema(self):
        with TestClient(app) as client:
            response = client.post("/scenarios", json={"csv_text": CSV, "plan": PLAN})
            self.assertEqual(response.status_code, 200)
            self.assertAlmostEqual(response.json()["scenarios"][0]["results"][0]["alternative"], 1549.5)
            self.assertEqual(response.json()["plan"]["factors"], ["price", "units"])
            self.assertIn("/scenarios", client.get("/openapi.json").json()["paths"])

    def test_http_semantic_failure(self):
        p = copy.deepcopy(PLAN)
        p["scenarios"][0]["adjustments"][0]["where"]["equals"] = "nonexistent"
        with TestClient(app) as client:
            response = client.post("/scenarios", json={"csv_text": CSV, "plan": p})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["detail"], "Adjustment scope matches no rows")

    def test_http_invalid_schema_and_zero_baseline(self):
        p = copy.deepcopy(PLAN)
        p["scenarios"][0]["adjustments"][0]["percent_change"] = -101
        with TestClient(app) as client:
            self.assertEqual(client.post("/scenarios", json={"csv_text": CSV, "plan": p}).status_code, 422)
            response = client.post("/scenarios", json={"csv_text": "x\n0\n", "plan": {
                "factors": ["x"], "scenarios": [{"name": "Double", "adjustments": [{"column": "x", "percent_change": 100}]}],
            }})
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.json()["scenarios"][0]["results"][0]["percent_change"])

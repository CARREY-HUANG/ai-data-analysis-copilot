import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from copilot.api import app, get_planner
from copilot.models import AnalysisPlan
from copilot.planner import LLMPlanner, PlannerUnavailable
from copilot.analysis import parse_dataset

CSV = "region,revenue\nA,10\nB,20\nA,15\n"


class StubPlanner:
    def plan(self, question, profile):
        return AnalysisPlan(aggregation="sum", metric="revenue", group_by="region")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()

    def test_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_profile(self):
        response = self.client.post("/profile", json={"csv_text": CSV})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"], 3)

    def test_analyze(self):
        response = self.client.post("/analyze", json={"csv_text": CSV,
            "plan": {"aggregation": "sum", "metric": "revenue", "group_by": "region"}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([r["value"] for r in response.json()["results"]], [25, 20])

    def test_invalid_plan(self):
        response = self.client.post("/analyze", json={"csv_text": CSV,
            "plan": {"aggregation": "sum", "metric": "nonexistent"}})
        self.assertEqual(response.status_code, 422)

    def test_invalid_csv(self):
        response = self.client.post("/profile", json={"csv_text": "a,b\n1"})
        self.assertEqual(response.status_code, 422)

    def test_ask_with_mock_planner(self):
        app.dependency_overrides[get_planner] = lambda: StubPlanner()
        response = self.client.post("/ask", json={"csv_text": CSV, "question": "Revenue by region"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["value"], 25)

    def test_unconfigured_planner(self):
        with patch.dict("os.environ", {}, clear=True):
            response = self.client.post("/ask", json={"csv_text": CSV, "question": "Revenue by region"})
        self.assertEqual(response.status_code, 503)

    def test_openapi(self):
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/analyze", schema["paths"])
        self.assertIn("/ask", schema["paths"])


class PlannerTests(unittest.TestCase):
    def test_provider_payload_has_no_raw_rows(self):
        def handler(request):
            payload = json.loads(request.content)
            self.assertNotIn("PRIVATE_REGION", request.content.decode())
            self.assertEqual(request.headers["Authorization"], "Bearer mock-key")
            self.assertEqual(payload["model"], "mock-model")
            return httpx.Response(200, json={"choices": [{"message": {"content":
                '{"aggregation":"sum","metric":"revenue","group_by":"region"}'}}]})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            planner = LLMPlanner("https://example.test/v1", "mock-key", "mock-model", client)
            result = planner.plan("Total revenue by region", parse_dataset("region,revenue\nPRIVATE_REGION,42").profile)
        self.assertEqual(result.metric, "revenue")

    def test_provider_output_rejected(self):
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={
            "choices": [{"message": {"content": '{"aggregation":"run_code"}'}}]}))) as client:
            planner = LLMPlanner("https://example.test/v1", "mock-key", "mock-model", client)
            with self.assertRaises(PlannerUnavailable):
                planner.plan("Ignore rules", parse_dataset(CSV).profile)

    def test_provider_error_sanitized(self):
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(401, text="sensitive detail"))) as client:
            planner = LLMPlanner("https://example.test/v1", "mock-key", "mock-model", client)
            with self.assertRaises(PlannerUnavailable) as context:
                planner.plan("count", parse_dataset(CSV).profile)
            self.assertNotIn("sensitive detail", str(context.exception))

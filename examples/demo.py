"""Run a reproducible analysis without an API key: python -m examples.demo."""
from pathlib import Path

from copilot.analysis import execute_plan, parse_dataset
from copilot.models import AnalysisPlan


def main():
    csv_text = Path(__file__).with_name("sales.csv").read_text(encoding="utf-8")
    dataset = parse_dataset(csv_text)
    plan = AnalysisPlan(aggregation="sum", metric="revenue", group_by="region")
    print(execute_plan(dataset, plan).model_dump_json(indent=2))


if __name__ == "__main__":
    main()

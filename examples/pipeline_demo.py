"""Run an explicit multi-step analytical workflow on synthetic data."""

from copilot.pipeline import PipelinePlan, execute_pipeline

CSV = """region,revenue,cost
North,100,60
North,100,95
South,200,100
South,100,80
"""
PLAN = {
    "steps": [
        {"operation": "derive", "name": "profit", "operator": "subtract", "left": "revenue", "right": "cost"},
        {"operation": "derive", "name": "margin", "operator": "divide", "left": "profit", "right": "revenue"},
        {"operation": "filter", "column": "margin", "operator": "gt", "value": 0.2},
        {"operation": "aggregate", "aggregation": "sum", "metric": "profit", "group_by": "region"},
    ]
}

if __name__ == "__main__":
    print(execute_pipeline(CSV, PipelinePlan.model_validate(PLAN)).model_dump_json(indent=2))

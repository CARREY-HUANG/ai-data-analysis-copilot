"""A reproducible, synthetic what-if analysis; no account or API key needed."""

from copilot.analysis import parse_dataset
from copilot.scenario import ScenarioPlan, execute_scenarios

CSV = """product,region,price,units
A,North,10,100
A,South,5,20
B,North,8,50
"""


def main():
    plan = ScenarioPlan.model_validate({
        "factors": ["price", "units"],
        "scenarios": [
            {
                "name": "Product A price and volume",
                "adjustments": [
                    {"column": "price", "percent_change": 10,
                     "where": {"column": "product", "equals": "A"}},
                    {"column": "units", "percent_change": -5,
                     "where": {"column": "product", "equals": "A"}},
                ],
            },
            {"name": "All units down", "adjustments": [{"column": "units", "percent_change": -10}]},
        ],
    })
    result = execute_scenarios(parse_dataset(CSV), plan)
    for scenario in result.scenarios:
        row = scenario.results[0]
        print(f"{scenario.name}: baseline={row.baseline:.2f} alternative={row.alternative:.2f} "
              f"delta={row.absolute_change:+.2f} percent={row.percent_change:+.2f}%")


if __name__ == "__main__":
    main()

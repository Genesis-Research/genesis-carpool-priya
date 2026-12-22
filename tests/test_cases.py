"""Runs every folder in tests/cases: input.json in, output.json expected out."""
import json
from pathlib import Path

import pytest

from cancellation import cancel_driver, without_drivers
from dataset import normalize_dataset, validate_dataset
from fares import route_fares
from matcher import generate_carpools
from test_matcher import check_hard_rules

CASES = sorted(p for p in (Path(__file__).parent / "cases").iterdir() if p.is_dir())


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("folder", CASES, ids=lambda p: p.name)
def test_case(folder):
    given, expected = read(folder / "input.json"), read(folder / "output.json")
    data = normalize_dataset(given)
    assert validate_dataset(data) == []

    rules = given.get("history"), given["travel_date"], given["take_turns"]
    result = generate_carpools(data, *rules)
    cancelled = given.get("cancelled_driver_ids", [])
    for driver_id in cancelled:
        result = cancel_driver(data, result, driver_id, *rules)
    data = without_drivers(data, cancelled)

    check_hard_rules(data, result)
    # fares_paise is optional in output.json, so it is checked only where given.
    fares = {r["driver_id"]: route_fares(data, r) for r in result["routes"]}
    for route in expected["routes"]:
        if "fares_paise" in route:
            assert route.pop("fares_paise") == fares[route["driver_id"]]
    assert {
        "routes": [{k: r[k] for k in ("driver_id", "pickup_order")} for r in result["routes"]],
        "unmatched_passenger_ids": result["unmatched_passenger_ids"],
        "unmatched_reason_codes": {p: r["code"] for p, r in result["unmatched_reasons"].items()},
        "summary": {k: result["summary"][k] for k in ("accommodated", "total_detour_km")},
    } == expected

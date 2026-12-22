"""Tests for QA's own tools: prove the validator catches every rule break,
and that the oracle agrees with the hand-worked fixture answers.
Run: python3 -m unittest discover -s qa -v
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from carpool_qa import (compute_fares, detour, load, never_matchable, solve_optimal, validate,  # noqa: E402
                        validate_fares, with_fares)
from fixtures import FIXTURES  # noqa: E402

MAIN = load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "employees.json"))
GOOD = {
    "routes": [
        {"driver_id": "D01", "pickup_order": ["P01", "P02"]},
        {"driver_id": "D02", "pickup_order": ["P05", "P04", "P03"]},
        {"driver_id": "D03", "pickup_order": ["P07", "P08"]},
        {"driver_id": "D04", "pickup_order": ["P10", "P11"]},
        {"driver_id": "D05", "pickup_order": ["P13", "P09"]},
        {"driver_id": "D06", "pickup_order": ["P15", "P16"]},
        {"driver_id": "D07", "pickup_order": ["P18", "P19", "P22"]},
        {"driver_id": "D08", "pickup_order": ["P20", "P06"]},
    ],
    "unmatched_passenger_ids": ["P12", "P14", "P17", "P21"],
}


def mutate(fn):
    r = copy.deepcopy(GOOD)
    fn(r)
    return validate(MAIN, r)


def route(r, did):
    return next(x for x in r["routes"] if x["driver_id"] == did)


class ValidatorCatchesViolations(unittest.TestCase):
    def test_known_good_answer_passes(self):
        self.assertEqual(validate(MAIN, GOOD), [])

    def test_passenger_in_two_cars(self):
        errs = mutate(lambda r: route(r, "D08").update(pickup_order=["P20", "P01"]))
        self.assertTrue(any("more than once" in e for e in errs), errs)

    def test_seat_overflow(self):
        errs = mutate(lambda r: (route(r, "D03").update(pickup_order=["P07", "P08", "P09"]),
                                 route(r, "D05").update(pickup_order=["P13"])))
        self.assertTrue(any("exceeds 2 seats" in e for e in errs), errs)

    def test_arrival_window_violation(self):
        # D06 arrives 09:00; P17 window 09:00-09:15 OK but P11 window 09:30-10:00 is not
        errs = mutate(lambda r: (route(r, "D06").update(pickup_order=["P15", "P16", "P11"]),
                                 route(r, "D04").update(pickup_order=["P10"])))
        self.assertTrue(any("outside P11's window" in e for e in errs), errs)

    def test_detour_violation(self):
        # D06 max detour 2; P17 costs 4
        errs = mutate(lambda r: (route(r, "D06").update(pickup_order=["P17"]),
                                 r["unmatched_passenger_ids"].remove("P17"),
                                 r["unmatched_passenger_ids"].extend(["P15", "P16"])))
        self.assertTrue(any("exceeds max 2" in e for e in errs), errs)

    def test_bad_pickup_order_breaks_detour(self):
        # D02 with P03 first then far P05 then P04: same people, worse order
        errs = mutate(lambda r: route(r, "D02").update(pickup_order=["P03", "P05", "P04"]))
        self.assertTrue(any("D02: detour" in e for e in errs), errs)

    def test_missing_empty_driver_route(self):
        errs = mutate(lambda r: r["routes"].pop())
        self.assertTrue(any("D08 missing" in e for e in errs), errs)

    def test_passenger_not_accounted_for(self):
        errs = mutate(lambda r: r["unmatched_passenger_ids"].remove("P21"))
        self.assertTrue(any("P21 not accounted" in e for e in errs), errs)

    def test_passenger_both_matched_and_unmatched(self):
        errs = mutate(lambda r: r["unmatched_passenger_ids"].append("P01"))
        self.assertTrue(any("both assigned" in e for e in errs), errs)

    def test_unknown_ids(self):
        errs = mutate(lambda r: r["routes"].append({"driver_id": "D99", "pickup_order": []}))
        self.assertTrue(any("D99" in e for e in errs), errs)
        errs = mutate(lambda r: route(r, "D01").update(pickup_order=["P01", "P99"]))
        self.assertTrue(any("P99" in e for e in errs), errs)

    def test_driver_used_as_passenger(self):
        errs = mutate(lambda r: route(r, "D01").update(pickup_order=["P01", "D08"]))
        self.assertTrue(any("D08" in e and "not a passenger" in e for e in errs), errs)

    def test_wrong_reported_detour(self):
        errs = mutate(lambda r: route(r, "D01").update(detour_km=0))
        self.assertTrue(any("reported detour_km" in e for e in errs), errs)


class DistanceModel(unittest.TestCase):
    def test_manhattan_detour_examples(self):
        office = {"x": 10, "y": 10}
        d = {"location": {"x": 0, "y": 10}}
        self.assertEqual(detour(office, d, []), 0)
        self.assertEqual(detour(office, d, [{"location": {"x": 5, "y": 12}}]), 4)
        self.assertEqual(detour(office, d, [{"location": {"x": 6, "y": 10}}, {"location": {"x": 3, "y": 10}}]), 6)


class OracleMatchesHandWorkedAnswers(unittest.TestCase):
    def test_main_dataset_best_possible(self):
        opt = solve_optimal(MAIN)
        self.assertEqual(validate(MAIN, opt), [])
        self.assertEqual(opt["matched"], 18)
        self.assertEqual(opt["total_detour_km"], 8)
        self.assertEqual(never_matchable(MAIN), ["P17", "P21"])

    def test_fixtures(self):
        for name, (data, exp) in FIXTURES.items():
            with self.subTest(name):
                opt = solve_optimal(data)
                self.assertEqual(validate(data, opt), [])
                if "matched" in exp:
                    self.assertEqual(opt["matched"], exp["matched"])
                if "total_detour_km" in exp:
                    self.assertEqual(opt["total_detour_km"], exp["total_detour_km"])


class Fares(unittest.TestCase):
    """Change request: ₹8/km, per-leg equal split in whole paise, leftovers in ascending ID order."""

    def test_customer_example(self):
        office = {"x": 10, "y": 0}
        d = {"id": "D1", "location": {"x": 0, "y": 0}}
        p = {"id": "P1", "location": {"x": 5, "y": 0}}
        self.assertEqual(compute_fares(office, d, [p]), {"D1": 6000, "P1": 2000})

    def test_fixture_fares_hand_worked(self):
        for name, (data, exp) in FIXTURES.items():
            if "fares" not in exp:
                continue
            with self.subTest(name):
                r = with_fares(data, solve_optimal(data))
                self.assertEqual({x["driver_id"]: x["fares_paise"] for x in r["routes"]}, exp["fares"])
                self.assertEqual(r["total_cost_paise"], exp["total_cost_paise"])
                self.assertEqual(validate_fares(data, r, require=True), [])

    def test_main_dataset_total_and_exact_sums(self):
        r = with_fares(MAIN, GOOD)
        self.assertEqual(r["total_cost_paise"], 65600)  # 82 km x 800 paise = ₹656.00
        for route in r["routes"]:
            self.assertTrue(all(isinstance(v, int) for v in route["fares_paise"].values()))
        self.assertEqual(route_fares(r, "D05"), {"D05": 4800, "P13": 3200, "P09": 800})
        self.assertEqual(validate(MAIN, r), [])

    # --- the validator must catch typical wrong implementations ---
    def wrong(self, did, fares):
        r = with_fares(MAIN, GOOD)
        next(x for x in r["routes"] if x["driver_id"] == did)["fares_paise"] = fares
        return validate(MAIN, r)

    def test_catches_whole_route_split_equally(self):
        # D01 route costs 8000; naive 3-way split of the whole trip ignores who was on board
        errs = self.wrong("D01", {"D01": 2667, "P01": 2667, "P02": 2666})
        self.assertTrue(any("P01 pays 2667" in e for e in errs), errs)

    def test_catches_rounding_that_loses_paise(self):
        errs = self.wrong("D01", {"D01": 4133, "P01": 2533, "P02": 1333})  # round-half-even style drift
        self.assertTrue(any("add up to 7999" in e for e in errs), errs)

    def test_catches_leftover_in_pickup_order(self):
        # FA03-style: leftovers must go by ID, not pickup order
        data, _ = FIXTURES["FA03_leftover_id_order_not_pickup_order"]
        r = with_fares(data, solve_optimal(data))
        r["routes"][0]["fares_paise"] = {"Z9": 7067, "B": 667, "A": 266}  # driver first, then pickup order
        errs = validate(data, r)
        self.assertTrue(any("Z9 pays 7067" in e for e in errs), errs)

    def test_catches_rupee_floats(self):
        errs = self.wrong("D05", {"D05": 48.0, "P13": 32.0, "P09": 8.0})
        self.assertTrue(any("whole paise" in e for e in errs), errs)

    def test_catches_unmatched_charged(self):
        errs = self.wrong("D06", {"D06": 2534, "P15": 933, "P16": 533, "P17": 0})
        self.assertTrue(any("unmatched passenger P17 is charged" in e for e in errs), errs)

    def test_catches_wrong_total(self):
        r = with_fares(MAIN, GOOD)
        r["total_cost_paise"] = 65599
        self.assertTrue(any("total_cost_paise" in e for e in validate(MAIN, r)))


def route_fares(result, did):
    return next(x for x in result["routes"] if x["driver_id"] == did)["fares_paise"]


if __name__ == "__main__":
    unittest.main()

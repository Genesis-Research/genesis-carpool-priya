"""Change request: a driver reports sick after the arrangement is published.

Part 1 (always runs): QA's re-plan checker catches each kind of wrong re-plan, and the
oracle matches the hand-worked answers.

Part 2 (black-box, needs the app): set CARPOOL_REPLAN_CMD with placeholders
  {input}    dataset path
  {previous} path to the arrangement made before the driver dropped out (export JSON shape)
  {sick}     comma-separated driver ids, e.g. D08 or D01,D03
  {output}   optional: file the app writes the new export to (else read from stdout)
e.g.
  CARPOOL_CMD="node app.js {input}" \
  CARPOOL_REPLAN_CMD="node app.js {input} --previous {previous} --sick {sick}" \
  python3 -m unittest discover -s qa -v

CARPOOL_REPLAN_POLICY = keep_car (default) | keep_ride | full: the policy Product chose.
"""
import copy
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from carpool_qa import (best_replan, load, metrics, never_matchable, replan_metrics,  # noqa: E402
                        solve_optimal, split_roles, validate, validate_fares, validate_replan,
                        with_fares, without_drivers)
from fixtures import REPLAN_FIXTURES  # noqa: E402
from test_app_blackbox import CMD, REQUIRE_FARES, REQUIRE_OPTIMAL, TIMEOUT_S, extract_json, run_app  # noqa: E402

REPLAN_CMD = os.environ.get("CARPOOL_REPLAN_CMD")
POLICY = os.environ.get("CARPOOL_REPLAN_POLICY", "keep_car")
MAIN = load(os.path.join(ROOT, "employees.json"))
BEFORE = solve_optimal(MAIN)


def route(r, did):
    return next(x for x in r["routes"] if x["driver_id"] == did)


class ReplanCheckerCatchesMistakes(unittest.TestCase):
    """Uses D01 sick on the main data (stranded: P01, P02)."""

    def good_after(self):
        return best_replan(MAIN, BEFORE, ["D01"], "keep_car")

    def test_correct_replan_passes(self):
        self.assertEqual(validate_replan(MAIN, BEFORE, self.good_after(), ["D01"]), [])

    def test_cancelled_driver_still_carrying(self):
        after = copy.deepcopy(BEFORE)
        errs = validate_replan(MAIN, BEFORE, after, ["D01"])
        self.assertTrue(any("cancelled driver D01 still has passengers" in e for e in errs), errs)

    def test_cancelled_driver_listed_with_empty_route(self):
        # Requirement: "The cancelled driver must have no route"
        after = self.good_after()
        after["routes"].append({"driver_id": "D01", "pickup_order": []})
        errs = validate_replan(MAIN, BEFORE, after, ["D01"])
        self.assertTrue(any("must have no route" in e for e in errs), errs)

    def test_other_driver_silently_dropped(self):
        after = self.good_after()
        after["routes"] = [r for r in after["routes"] if r["driver_id"] != "D03"]
        after["unmatched_passenger_ids"] += ["P07", "P08"]
        errs = validate_replan(MAIN, BEFORE, after, ["D01"])
        self.assertTrue(any("D03 missing" in e for e in errs), errs)

    def test_stranded_passenger_dropped_silently(self):
        after = self.good_after()
        after["unmatched_passenger_ids"].remove("P01")
        errs = validate_replan(MAIN, BEFORE, after, ["D01"])
        self.assertTrue(any("P01 not accounted" in e for e in errs), errs)

    def test_healthy_passenger_bumped_out(self):
        after = self.good_after()
        route(after, "D08")["pickup_order"].remove("P06")
        after["unmatched_passenger_ids"].append("P06")
        errs = validate_replan(MAIN, BEFORE, after, ["D01"], "keep_car")
        self.assertTrue(any("P06 had a seat with healthy driver D08" in e for e in errs), errs)
        errs = validate_replan(MAIN, BEFORE, after, ["D01"], "keep_ride")
        self.assertTrue(any("P06 had a ride" in e for e in errs), errs)
        self.assertEqual(validate_replan(MAIN, BEFORE, after, ["D01"], "full"), [])

    def test_vacant_seat_given_to_previously_unmatched(self):
        # P12 (Kharadi) was unmatched before; cancelling D05 frees seats -> P12 must NOT get one
        before = BEFORE
        after = best_replan(MAIN, before, ["D05"], "keep_car")
        self.assertEqual(validate_replan(MAIN, before, after, ["D05"]), [])
        route(after, "D04")["pickup_order"].append("P12")  # P12 was unmatched before
        after["unmatched_passenger_ids"].remove("P12")
        errs = validate_replan(MAIN, before, after, ["D05"])
        self.assertTrue(any("P12 was unmatched before" in e for e in errs), errs)

    def test_stale_fares_after_rehome_caught(self):
        # R01: P1 is squeezed into D2 BEFORE P2, so D2's fares must change. Old fares = defect.
        data, before, sick, _ = REPLAN_FIXTURES["R01_rehome_into_free_seat"]
        stale = with_fares(data, before)
        after = with_fares(data, best_replan(data, before, sick))
        d2 = next(r for r in after["routes"] if r["driver_id"] == "D2")
        d2["fares_paise"] = dict(next(r for r in stale["routes"] if r["driver_id"] == "D2")["fares_paise"], P1=0)
        errs = validate_replan(data, before, after, sick)
        self.assertTrue(any("fares add up" in e or "pays" in e for e in errs), errs)

    def test_rehome_that_breaks_detour(self):
        # Squeeze P01 into D06 (Kalyani Nagar, far side of town, max 2 km)
        after = self.good_after()
        route(after, "D06")["pickup_order"].append("P01")
        after["unmatched_passenger_ids"].remove("P01")
        errs = validate_replan(MAIN, BEFORE, after, ["D01"])
        self.assertTrue(any("D06" in e for e in errs), errs)

    def test_unknown_sick_id(self):
        errs = validate_replan(MAIN, BEFORE, self.good_after(), ["P01"])
        self.assertTrue(any("not a driver" in e for e in errs), errs)


class ReplanOracleMainDataset(unittest.TestCase):
    """Hand-checked expectations on employees.json, starting from QA's optimal plan (18 matched / 8 km)."""

    EXPECTED_KEEP_CAR = {"D01": 16, "D02": 15, "D03": 16, "D04": 16, "D05": 16, "D06": 16, "D07": 15, "D08": 16}

    def test_keep_car_nobody_can_be_rehomed(self):
        for d, matched in self.EXPECTED_KEEP_CAR.items():
            with self.subTest(sick=d):
                r = best_replan(MAIN, BEFORE, [d], "keep_car")
                self.assertEqual(r["matched"], matched)
                self.assertEqual(replan_metrics(MAIN, BEFORE, r, [d])["rehomed"], [])

    def test_full_replan_bumps_P05_when_D08_sick(self):
        r = best_replan(MAIN, BEFORE, ["D08"], "full")
        m = replan_metrics(MAIN, BEFORE, r, ["D08"])
        self.assertEqual(r["matched"], 17)
        self.assertEqual(m["lost_ride_although_driver_healthy"], ["P05"])

    def test_fixtures(self):
        for name, (data, before, sick, exp) in REPLAN_FIXTURES.items():
            with self.subTest(name):
                self.assertEqual(validate(data, before), [], "fixture's before-plan must be valid")
                r = best_replan(data, before, sick, "keep_car")
                self.assertEqual(validate_replan(data, before, r, sick), [])
                self.assertEqual(len(replan_metrics(data, before, r, sick)["rehomed"]), exp["rehomed"])


class D02DemoScenario(unittest.TestCase):
    """The customer's demo: cancel D02 on the main dataset (QA's optimal plan as the starting point)."""

    def test_P04_can_never_be_rehomed(self):
        # Only D02 can legally carry P04 (Wakad): independent of any starting plan.
        self.assertEqual(never_matchable(without_drivers(MAIN, ["D02"])), ["P04", "P17", "P21"])

    def test_no_arrangement_beats_15(self):
        # Even a full re-plan of everyone carries at most 15 once D02 is gone
        self.assertEqual(solve_optimal(without_drivers(MAIN, ["D02"]))["matched"], 15)

    def test_expected_outcome_from_qa_plan(self):
        self.assertEqual(route(BEFORE, "D02")["pickup_order"], ["P05", "P04", "P03"])
        for policy in ("keep_car", "keep_ride", "full"):
            with self.subTest(policy=policy):
                r = best_replan(MAIN, BEFORE, ["D02"], policy)
                m = replan_metrics(MAIN, BEFORE, r, ["D02"])
                self.assertEqual(r["matched"], 15)
                self.assertEqual(m["rehomed"], [])
                self.assertEqual(sorted(m["still_unmatched_from_sick_car"]), ["P03", "P04", "P05"])
                self.assertEqual(m["lost_ride_although_driver_healthy"], [])
                self.assertEqual(m["cars_changed"], [])


def run_replan(dataset, before, sick):
    with tempfile.TemporaryDirectory() as tmp:
        paths = {k: os.path.join(tmp, f"{k}.json") for k in ("input", "previous", "output")}
        for k, v in (("input", dataset), ("previous", before)):
            with open(paths[k], "w") as f:
                json.dump(v, f)
        cmd = REPLAN_CMD
        for k, p in paths.items():
            cmd = cmd.replace("{" + k + "}", shlex.quote(p))
        cmd = cmd.replace("{sick}", shlex.quote(",".join(sick)))
        proc = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)
        if proc.returncode != 0:
            raise AssertionError(f"app exited {proc.returncode}\nstderr:\n{proc.stderr[-2000:]}")
        if "{output}" in REPLAN_CMD:
            with open(paths["output"]) as f:
                return json.load(f)
        return extract_json(proc.stdout)


@unittest.skipUnless(REPLAN_CMD, "set CARPOOL_REPLAN_CMD to test the app's sick-driver re-plan")
class AppReplanFixtures(unittest.TestCase):
    def test_fixtures(self):
        for name, (data, before, sick, exp) in REPLAN_FIXTURES.items():
            with self.subTest(name):
                after = run_replan(data, before, sick)
                self.assertEqual(validate_replan(data, before, after, sick, POLICY), [])
                got = {p for r in after["routes"] for p in r["pickup_order"]}
                for pid in exp.get("must_not_match", []):
                    self.assertNotIn(pid, got)
                if POLICY == "keep_car":
                    m = replan_metrics(data, before, after, sick)
                    self.assertEqual(len(m["rehomed"]), exp["rehomed"], f"{name}: rehomed")
                    for did, order in exp.get("pickup_order", {}).items():
                        self.assertEqual(next(r for r in after["routes"] if r["driver_id"] == did)["pickup_order"],
                                         order, f"{name}: new pickup order for {did}")

    def test_unknown_sick_id_rejected(self):
        data, before, _, _ = REPLAN_FIXTURES["R01_rehome_into_free_seat"]
        with self.assertRaises(AssertionError, msg="app should refuse a sick id that is not a driver"):
            run_replan(data, before, ["NOBODY"])


@unittest.skipUnless(REPLAN_CMD and CMD, "set CARPOOL_CMD and CARPOOL_REPLAN_CMD")
class AppReplanMainDataset(unittest.TestCase):
    """Starts from the app's OWN plan, then makes each driver sick in turn."""

    @classmethod
    def setUpClass(cls):
        cls.before, _ = run_app(MAIN)

    def test_each_driver_sick(self):
        for did in sorted(split_roles(MAIN)[0]):
            with self.subTest(sick=did):
                after = run_replan(MAIN, self.before, [did])
                self.assertEqual(validate_replan(MAIN, self.before, after, [did], POLICY), [])
                best = best_replan(MAIN, self.before, [did], POLICY)
                got = metrics(MAIN, dict(after, routes=[r for r in after["routes"] if r["driver_id"] != did]))
                if REQUIRE_OPTIMAL:
                    self.assertEqual(got["matched"], best["matched"], f"{did} sick: matched")

    def test_D02_demo(self):
        """Customer's demo case."""
        after = run_replan(MAIN, self.before, ["D02"])
        self.assertEqual(validate_replan(MAIN, self.before, after, ["D02"], POLICY), [])
        self.assertNotIn("D02", [r["driver_id"] for r in after["routes"]], "cancelled driver must have no route")
        self.assertIn("P04", after["unmatched_passenger_ids"], "only D02 can carry P04")
        best = best_replan(MAIN, self.before, ["D02"], POLICY)
        m = replan_metrics(MAIN, self.before, after, ["D02"])
        print(f"\n[D02 cancelled, {POLICY}] {m}")
        self.assertEqual(m["matched_after"], best["matched"])
        if REQUIRE_FARES:
            self.assertEqual(validate_fares(MAIN, after, require=True), [], "fares after cancelling D02")
            self.assertNotIn("D02", {e for r in after["routes"] for e in r.get("fares_paise", {})})

    def test_two_drivers_sick(self):
        after = run_replan(MAIN, self.before, ["D01", "D08"])
        self.assertEqual(validate_replan(MAIN, self.before, after, ["D01", "D08"], POLICY), [])

    def test_cancel_one_after_another(self):
        """Cancel D02, then later D08 from the UPDATED plan ({sick} carries all cancellations so far)."""
        after1 = run_replan(MAIN, self.before, ["D02"])
        after2 = run_replan(MAIN, after1, ["D02", "D08"])
        self.assertEqual(validate_replan(MAIN, after1, after2, ["D02", "D08"], POLICY), [])

    def test_cancelling_a_passenger_rejected(self):
        with self.assertRaises(AssertionError, msg="P01 is a passenger, not an active driver"):
            run_replan(MAIN, self.before, ["P01"])

    def test_replan_is_not_a_fresh_plan_in_disguise(self):
        """Under keep_car/keep_ride, nobody in a healthy car should be affected."""
        if POLICY == "full":
            self.skipTest("full re-plan allows changes")
        after = run_replan(MAIN, self.before, ["D08"])
        m = replan_metrics(MAIN, self.before, after, ["D08"])
        self.assertEqual(m["lost_ride_although_driver_healthy"], [])


if __name__ == "__main__":
    unittest.main()

"""Black-box tests against the real application, whatever its stack.

Tell the tests how to run the app with CARPOOL_CMD, using {input} for the dataset path
and (optionally) {output} for a file the app writes its JSON export to.
If {output} is absent, the JSON export is read from the app's stdout.

  CARPOOL_CMD="node app.js {input}"                      python3 -m unittest qa.test_app_blackbox -v
  CARPOOL_CMD="python3 main.py --data {input} --out {output}" python3 -m unittest qa.test_app_blackbox -v

Harness self-check (uses the QA oracle as a stand-in app):
  CARPOOL_CMD="python3 qa/oracle.py {input}" python3 -m unittest discover -s qa -v

Optional: CARPOOL_REQUIRE_OPTIMAL=0 turns the "best possible" checks into warnings
(useful if Product decides a different objective than max-matched/min-detour).
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from carpool_qa import load, metrics, never_matchable, solve_optimal, validate, validate_fares  # noqa: E402
from fixtures import FIXTURES, dense_neighbourhood, large_random, main_dataset_variants  # noqa: E402

CMD = os.environ.get("CARPOOL_CMD")
REQUIRE_OPTIMAL = os.environ.get("CARPOOL_REQUIRE_OPTIMAL", "1") != "0"
# Fares are optional in the export per the brief; QA needs them to verify automatically.
REQUIRE_FARES = os.environ.get("CARPOOL_REQUIRE_FARES", "1") != "0"
TIMEOUT_S = float(os.environ.get("CARPOOL_TIMEOUT", "30"))
MAIN_PATH = os.path.join(ROOT, "employees.json")


def extract_json(text):
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1:
            raise AssertionError(f"no JSON found in app output:\n{text[:500]}")
        return json.loads(text[start:end + 1])


def run_app(dataset):
    """Write dataset to a temp file, run the app, return (parsed result, seconds)."""
    with tempfile.TemporaryDirectory() as tmp:
        inp = os.path.join(tmp, "input.json")
        out = os.path.join(tmp, "output.json")
        with open(inp, "w") as f:
            json.dump(dataset, f)
        cmd = CMD.replace("{input}", shlex.quote(inp)).replace("{output}", shlex.quote(out))
        t0 = time.time()
        proc = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)
        elapsed = time.time() - t0
        if proc.returncode != 0:
            raise AssertionError(f"app exited {proc.returncode}\nstderr:\n{proc.stderr[-2000:]}")
        if "{output}" in CMD:
            with open(out) as f:
                return json.load(f), elapsed
        return extract_json(proc.stdout), elapsed


def matched_ids(result):
    return {p for r in result["routes"] for p in r["pickup_order"]}


@unittest.skipUnless(CMD, "set CARPOOL_CMD to run black-box tests against the app")
class MainDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(MAIN_PATH)
        cls.result, cls.elapsed = run_app(cls.data)
        cls.m = metrics(cls.data, cls.result)
        cls.opt = solve_optimal(cls.data)
        print(f"\n[main dataset] {cls.m}  (best possible: matched={cls.opt['matched']}, "
              f"detour={cls.opt['total_detour_km']}) in {cls.elapsed:.2f}s")

    def test_TC01_hard_constraints(self):
        self.assertEqual(validate(self.data, self.result), [])

    def test_TC02_all_eight_drivers_listed(self):
        self.assertEqual(sorted(r["driver_id"] for r in self.result["routes"]),
                         [f"D0{i}" for i in range(1, 9)])

    def test_TC03_never_matchable_passengers_are_unmatched(self):
        for pid in never_matchable(self.data):  # P17, P21
            self.assertIn(pid, self.result["unmatched_passenger_ids"])

    def test_TC04_max_people_reach_office(self):
        msg = f"app matched {self.m['matched']}, best possible is {self.opt['matched']}"
        if REQUIRE_OPTIMAL:
            self.assertEqual(self.m["matched"], self.opt["matched"], msg)
        elif self.m["matched"] < self.opt["matched"]:
            print("WARNING:", msg)

    def test_TC05_min_detour_at_max_matched(self):
        if self.m["matched"] != self.opt["matched"]:
            self.skipTest("only meaningful when match count is optimal")
        msg = f"app detour {self.m['total_detour_km']} km, best possible {self.opt['total_detour_km']} km"
        if REQUIRE_OPTIMAL:
            self.assertEqual(self.m["total_detour_km"], self.opt["total_detour_km"], msg)
        elif self.m["total_detour_km"] > self.opt["total_detour_km"]:
            print("WARNING:", msg)

    def test_TC06_deterministic(self):
        again, _ = run_app(self.data)
        self.assertEqual(again, self.result, "same input produced a different arrangement")

    def test_TC07_input_order_independent(self):
        shuffled = main_dataset_variants(self.data)
        res, _ = run_app(shuffled)
        self.assertEqual(validate(shuffled, res), [])
        self.assertEqual(metrics(shuffled, res)["matched"], self.m["matched"],
                         "shuffling employee order changed how many people get a ride")

    def test_TC09_fares_exact_for_every_route(self):
        if not REQUIRE_FARES and not any("fares_paise" in r for r in self.result["routes"]):
            self.skipTest("app does not export fares_paise; verify fares manually (TC90-TC99)")
        self.assertEqual(validate_fares(self.data, self.result, require=True), [])
        print(f"[main dataset] total cost ₹{metrics(self.data, self.result)['total_route_km'] * 8:.2f}")

    def test_TC08_dataset_file_not_modified(self):
        self.assertEqual(load(MAIN_PATH), self.data)


@unittest.skipUnless(CMD, "set CARPOOL_CMD to run black-box tests against the app")
class EdgeCases(unittest.TestCase):
    def test_fixtures(self):
        for name, (data, exp) in FIXTURES.items():
            with self.subTest(name):
                res, _ = run_app(data)
                self.assertEqual(validate(data, res), [], f"{name}: hard constraint broken")
                got = matched_ids(res)
                for pid in exp.get("must_not_match", []):
                    self.assertNotIn(pid, got, f"{name}: {pid} cannot legally be matched")
                for did, order in exp.get("pickup_order", {}).items():
                    r = next(r for r in res["routes"] if r["driver_id"] == did)
                    self.assertEqual(r["pickup_order"], order, f"{name}: pickup order")
                if "fares" in exp and (REQUIRE_FARES or any("fares_paise" in r for r in res["routes"])):
                    self.assertEqual(validate_fares(data, res, require=True), [], f"{name}: fares")
                    for did, fares in exp["fares"].items():
                        r = next(r for r in res["routes"] if r["driver_id"] == did)
                        self.assertEqual(r.get("fares_paise"), fares, f"{name}: fares for {did}")
                if REQUIRE_OPTIMAL:
                    for pid in exp.get("must_match", []):
                        self.assertIn(pid, got, f"{name}: {pid} should get a ride")
                    if "matched" in exp:
                        self.assertEqual(len(got), exp["matched"], f"{name}: matched count")
                    if "total_detour_km" in exp:
                        self.assertEqual(metrics(data, res)["total_detour_km"], exp["total_detour_km"],
                                         f"{name}: total detour")


@unittest.skipUnless(CMD, "set CARPOOL_CMD to run black-box tests against the app")
class ScaleAndRobustness(unittest.TestCase):
    def test_TC40_large_dataset_valid_and_fast(self):
        data = large_random()
        res, elapsed = run_app(data)
        self.assertEqual(validate(data, res), [])
        print(f"\n[large 300 employees] {metrics(data, res)} in {elapsed:.2f}s")
        self.assertLess(elapsed, TIMEOUT_S)

    def test_TC42_dense_30_person_neighbourhood_fast(self):
        """Same size as the brief (30 people) but everyone lives close together, 4-seat cars."""
        data = dense_neighbourhood()
        try:
            res, elapsed = run_app(data)
        except subprocess.TimeoutExpired:
            self.fail(f"app did not answer within {TIMEOUT_S:.0f}s for a 30-person dataset (QA-04)")
        self.assertEqual(validate(data, res), [])
        print(f"\n[dense 30 people] {metrics(data, res)} in {elapsed:.1f}s")

    def test_TC41_missing_file_fails_cleanly(self):
        cmd = CMD.replace("{input}", "/nonexistent/nope.json").replace("{output}", "/tmp/_carpool_unused.json")
        proc = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)
        self.assertNotEqual(proc.returncode, 0, "app should signal an error for a missing input file")
        self.assertNotIn("Traceback", proc.stdout + proc.stderr, "show a friendly message, not a stack trace")


if __name__ == "__main__":
    unittest.main()

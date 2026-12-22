"""Reference solver (QA oracle): prints the best arrangement in the export format.

  python3 qa/oracle.py employees.json
  python3 qa/oracle.py employees.json --previous before.json --sick D08 [--policy keep_car|keep_ride|full]

Goal: maximise passengers matched, then minimise total detour. Output includes fares_paise
(₹8/km per-leg split) on every route and total_cost_paise. Exact search for small
datasets (<= 30 passengers); falls back to a greedy baseline above that.
Also usable as a stand-in app to prove the black-box test harness works:
  CARPOOL_CMD="python3 qa/oracle.py {input}" \\
  CARPOOL_REPLAN_CMD="python3 qa/oracle.py {input} --previous {previous} --sick {sick}" \\
  python3 -m unittest discover -s qa -v
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from carpool_qa import POLICIES, best_replan, load, solve_greedy, solve_optimal, split_roles, with_fares  # noqa: E402,E501

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--previous")
    ap.add_argument("--sick", default="")
    ap.add_argument("--policy", default="keep_car", choices=POLICIES)
    a = ap.parse_args()
    try:
        data = load(a.dataset)
        prev = load(a.previous) if a.previous else None
    except (OSError, ValueError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        sys.exit(1)
    sick = [s for s in a.sick.split(",") if s]
    drivers = split_roles(data)[0]
    bad = [s for s in sick if s not in drivers]
    if bad:
        print(f"error: {bad} are not drivers in this dataset", file=sys.stderr)
        sys.exit(1)
    if prev is not None:
        out = best_replan(data, prev, sick, a.policy)
    else:
        out = solve_optimal(data) if len(split_roles(data)[1]) <= 30 else solve_greedy(data)
    print(json.dumps(with_fares(data, out), indent=2))

"""Validate a "driver reported sick" re-plan.

Usage:
  python3 qa/validate_replan.py DATASET BEFORE.json AFTER.json SICK_IDS [--policy keep_car|keep_ride|full]
  e.g. python3 qa/validate_replan.py employees.json before.json after.json D08
       python3 qa/validate_replan.py employees.json before.json after.json D01,D03 --policy full

BEFORE = the app's export before the driver dropped out; AFTER = export after re-planning.
Exit code 0 = valid, 1 = violations.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from carpool_qa import POLICIES, best_replan, load, replan_metrics, validate, validate_replan  # noqa: E402


def main():
    args = sys.argv[1:]
    policy = "keep_car"
    if "--policy" in args:
        i = args.index("--policy")
        policy = args[i + 1]
        del args[i:i + 2]
    if len(args) != 4 or policy not in POLICIES:
        print(__doc__)
        sys.exit(2)
    data, before, after = load(args[0]), load(args[1]), load(args[2])
    sick = [s.strip() for s in args[3].split(",") if s.strip()]

    pre = validate(data, before)
    if pre:
        print("WARNING: the BEFORE plan itself breaks rules:", *pre, sep="\n  - ")
    errors = validate_replan(data, before, after, sick, policy)
    print(f"RE-PLAN ({policy}) after {sick} reported sick:", "PASS" if not errors else f"FAIL ({len(errors)})")
    for e in errors:
        print("  -", e)
    m = replan_metrics(data, before, after, sick)
    print()
    for k, v in m.items():
        print(f"  {k:36} {v}")
    best = best_replan(data, before, sick, policy)
    print(f"\n  best possible under {policy}: matched {best['matched']}, detour {best['total_detour_km']} km")
    if m["matched_after"] < best["matched"]:
        print(f"  GAP: {best['matched'] - m['matched_after']} more passenger(s) could have been carried")
    elif m["total_detour_after_km"] > best["total_detour_km"]:
        print(f"  GAP: {m['total_detour_after_km'] - best['total_detour_km']} km more detour than needed")
    else:
        print("  OPTIMAL under this policy")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()

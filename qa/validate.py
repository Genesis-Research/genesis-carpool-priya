"""Validate an exported carpool result against its dataset.

Usage:
  python3 qa/validate.py employees.json result.json
  python3 qa/validate.py employees.json -          # read result JSON from stdin (paste the app's export)

Exit code 0 = all hard constraints pass, 1 = violations found.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from carpool_qa import load, metrics, never_matchable, solve_optimal, validate, with_fares  # noqa: E402


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    dataset = load(sys.argv[1])
    result = json.load(sys.stdin) if sys.argv[2] == "-" else load(sys.argv[2])

    errors = validate(dataset, result)
    m = metrics(dataset, result)
    print("HARD CONSTRAINTS:", "PASS" if not errors else f"FAIL ({len(errors)} violations)")
    for e in errors:
        print("  -", e)
    print("\nMETRICS:")
    for k, v in m.items():
        print(f"  {k:26} {v}")

    has_fares = any("fares_paise" in r for r in result.get("routes", []))
    print(f"  {'total_cost':26} ₹{m['total_route_km'] * 8:.2f}  "
          f"(fares_paise {'present and checked above' if has_fares else 'NOT in export: verify on screen'})")
    if not has_fares and not errors:
        print("\nEXPECTED FARES (paise) for this arrangement:")
        for r in with_fares(dataset, result)["routes"]:
            print(f"  {r['driver_id']:6} {r['fares_paise']}")

    opt = solve_optimal(dataset)
    print("\nAGAINST THE BEST POSSIBLE (max matched, then min detour):")
    print(f"  best matched               {opt['matched']}  (app: {m['matched']})")
    print(f"  best total detour          {opt['total_detour_km']} km at that match count  (app: {m['total_detour_km']} km)")
    print(f"  never matchable by anyone  {never_matchable(dataset)}")
    if m["matched"] < opt["matched"]:
        print(f"  GAP: app leaves {opt['matched'] - m['matched']} passenger(s) behind who could have been carried")
    elif m["total_detour_km"] > opt["total_detour_km"]:
        print(f"  GAP: same match count, but {m['total_detour_km'] - opt['total_detour_km']} km more detour than needed")
    else:
        print("  OPTIMAL for the team's goal")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()

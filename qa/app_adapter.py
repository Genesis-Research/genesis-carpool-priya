"""QA adapter: drives the app's own engine (matcher.py, cancellation.py, fares.py)
from the command line, so the black-box tests can run against the real app.
QA code only: it calls the app's public functions and changes none of them.

  python3 qa/app_adapter.py DATASET                                   # daily plan
  python3 qa/app_adapter.py DATASET --previous PLAN.json --sick D02   # cancel driver(s)

--sick is cumulative (all drivers cancelled so far, e.g. D02,D08); drivers already
listed in the previous plan's cancelled_driver_ids are not cancelled twice.
--seed is the app's tie-break seed (the UI uses the travel date); default 2026-12-22.

Every route gets fares_paise from the app's fares.route_fares, plus total_cost_paise.

Run the whole QA suite against the app:
  CARPOOL_CMD="python3 qa/app_adapter.py {input}" \\
  CARPOOL_REPLAN_CMD="python3 qa/app_adapter.py {input} --previous {previous} --sick {sick}" \\
  python3 -m unittest discover -s qa -v
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cancellation import cancel_driver  # noqa: E402
from dataset import normalize_dataset, validate_dataset  # noqa: E402
from fares import route_fares  # noqa: E402
from matcher import MatchingError, generate_carpools  # noqa: E402


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        fail(f"cannot open {what} {path}: {e.strerror}")
    except ValueError as e:
        fail(f"{what} {path} is not valid JSON: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dataset")
    ap.add_argument("--previous", help="plan to update (export JSON)")
    ap.add_argument("--sick", default="", help="comma-separated cancelled driver IDs")
    ap.add_argument("--seed", default="2026-12-22")
    a = ap.parse_args()

    data = normalize_dataset(read_json(a.dataset, "dataset"))
    problems = validate_dataset(data)
    if problems:
        fail("dataset has problems:\n  " + "\n  ".join(problems))

    try:
        if a.previous:
            plan = read_json(a.previous, "previous plan")
            done = set(plan.get("cancelled_driver_ids", []))
            for did in [s.strip() for s in a.sick.split(",") if s.strip()]:
                if did not in done:
                    plan = cancel_driver(data, plan, did, seed=a.seed)
                    done.add(did)
            result = plan
        else:
            result = generate_carpools(data, seed=a.seed)
    except MatchingError as e:
        fail(str(e))

    total = 0
    for route in result["routes"]:
        route["fares_paise"] = route_fares(data, route)
        total += sum(route["fares_paise"].values())
    result["total_cost_paise"] = total
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()

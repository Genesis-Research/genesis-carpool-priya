"""Aggressive differential fuzzing of the app's engine against QA's independent oracle.

  python3 qa/fuzz_app.py [N] [SEED]        (default 500 random datasets, seed 1)

For every random dataset it checks, against QA's own code (never the app's):
  daily plan   hard rules, reported km/detour, max passengers, min detour, summary numbers,
               fares to the paisa, determinism, file-order independence,
               "why unmatched" codes AND the numbers quoted in the explanation,
               "what would let more people travel" suggestions (claimed numbers + missing ones)
  cancellation one random driver cancelled from the app's own plan, judged by the Product
               decisions: everyone keeps their car, vacant seats only for the cancelled
               driver's passengers, as many of them re-homed as possible; plus the
               before/after change list shown to the organiser.
Prints one line per defect category with the smallest reproducing dataset, and saves
each to qa/fuzz_findings/<category>.json.
"""
import itertools
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import cancellation as app_cancel  # noqa: E402
import matcher as app  # noqa: E402
from dataset import normalize_dataset  # noqa: E402
from fares import route_fares  # noqa: E402

import carpool_qa as qa  # noqa: E402

TIMES = ["08:30", "08:45", "09:00", "09:15", "09:30"]


def random_dataset(rnd):
    """Half sparse (anything goes), half dense (overlapping windows, cars compete for people)."""
    if rnd.random() < 0.5:
        return dense_dataset(rnd)
    n_d, n_p = rnd.randint(1, 4), rnd.randint(1, 7)
    span = rnd.choice([4, 8, 12])
    emps = []
    for i in range(n_d):
        emps.append({"id": f"D{i + 1}", "name": f"Drv{i + 1}", "area": "A",
                     "location": {"x": rnd.randint(0, span), "y": rnd.randint(0, span)}, "role": "driver",
                     "passenger_seats": rnd.randint(0, 3), "arrival_time": rnd.choice(TIMES[1:4]),
                     "max_detour_km": rnd.randint(0, 6)})
    for i in range(n_p):
        a = rnd.randint(0, len(TIMES) - 1)
        b = rnd.randint(a, min(a + 2, len(TIMES) - 1))
        emps.append({"id": f"P{i + 1}", "name": f"Pax{i + 1}", "area": "A",
                     "location": {"x": rnd.randint(0, span), "y": rnd.randint(0, span)}, "role": "passenger",
                     "arrival_earliest": TIMES[a], "arrival_latest": TIMES[b]})
    rnd.shuffle(emps)
    return {"name": "fuzz", "office": {"name": "O", "location": {"x": rnd.randint(0, span),
                                                                 "y": rnd.randint(0, span)}},
            "employees": emps}


def dense_dataset(rnd):
    n_d, n_p = rnd.randint(2, 4), rnd.randint(4, 9)
    span = rnd.choice([4, 6])
    emps = []
    for i in range(n_d):
        emps.append({"id": f"D{i + 1}", "name": f"Drv{i + 1}", "area": "A",
                     "location": {"x": rnd.randint(0, span), "y": rnd.randint(0, span)}, "role": "driver",
                     "passenger_seats": rnd.randint(1, 3), "arrival_time": rnd.choice(["09:00", "09:15"]),
                     "max_detour_km": rnd.randint(1, 8)})
    for i in range(n_p):
        early, late = rnd.choice([("08:45", "09:15"), ("09:00", "09:00"), ("09:15", "09:30"), ("08:30", "09:30")])
        emps.append({"id": f"P{i + 1}", "name": f"Pax{i + 1}", "area": "A",
                     "location": {"x": rnd.randint(0, span), "y": rnd.randint(0, span)}, "role": "passenger",
                     "arrival_earliest": early, "arrival_latest": late})
    rnd.shuffle(emps)
    return {"name": "fuzz-dense", "office": {"name": "O", "location": {"x": rnd.randint(0, span),
                                                                       "y": rnd.randint(0, span)}},
            "employees": emps}


def export(app_result):
    return {"routes": [{"driver_id": r["driver_id"], "pickup_order": r["pickup_order"],
                        "detour_km": r["detour_km"], "route_distance_km": r["route_distance_km"]}
                       for r in app_result["routes"]],
            "unmatched_passenger_ids": app_result["unmatched_passenger_ids"]}


def cars(result):
    return {r["driver_id"]: tuple(r["pickup_order"]) for r in result["routes"]}


class Findings:
    def __init__(self):
        self.found = {}

    def add(self, category, raw, detail, extra=None):
        size = len(raw["employees"])
        if category not in self.found or size < self.found[category][0]:
            self.found[category] = (size, raw, detail, extra or {})


def check_reasons(raw, data, res, opt_count, f):
    _, passengers = qa.split_roles(raw)
    drivers = qa.split_roles(raw)[0]
    office = raw["office"]["location"]
    if set(res["unmatched_reasons"]) != set(res["unmatched_passenger_ids"]):
        f.add("reasons_keys_mismatch", raw, "unmatched_reasons keys != unmatched passengers")
    for pid, reason in res["unmatched_reasons"].items():
        p = passengers[pid]
        in_window = [d for d in drivers.values() if qa.window_ok(d, p)]
        alone_ok = [d for d in in_window
                    if d["passenger_seats"] >= 1 and qa.detour(office, d, [p]) <= d["max_detour_km"]]
        truth = ("no_driver_in_window" if not in_window else
                 "no_reachable_driver" if not alone_ok else "outcompeted")
        if reason["code"] != truth:
            f.add(f"reason_code_wrong:{reason['code']}->{truth}", raw, f"{pid}: app says {reason['code']}, "
                  f"truth {truth}: {reason['text']}")
            continue
        if truth != "outcompeted":
            continue
        forced = qa.solve_optimal(raw, required=[pid])
        m = re.search(r"cut the number of passengers carried from (\d+) to (\d+)", reason["text"])
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a != opt_count or b != forced["matched"]:
                f.add("reason_numbers_wrong:carried", raw,
                      f"{pid}: says {a}->{b}, truth {opt_count}->{forced['matched']}: {reason['text']}")
            continue
        if forced["matched"] < opt_count:
            f.add("reason_misses_fewer_carried", raw,
                  f"{pid}: forcing them carries {forced['matched']} < {opt_count}, but text: {reason['text']}")
            continue
        m = re.search(r"raise total detour from (\d+) to (\d+) km", reason["text"])
        if m:
            x, y = int(m.group(1)), int(m.group(2))
            if x != res["summary"]["total_detour_km"] or y != forced["total_detour_km"]:
                f.add("reason_numbers_wrong:detour", raw,
                      f"{pid}: says {x}->{y}, truth {res['summary']['total_detour_km']}->"
                      f"{forced['total_detour_km']}: {reason['text']}")


def check_improvements(raw, data, res, f):
    ideas = {i["change"]: i for i in app.improvements(data, res["summary"])}
    for d in qa.split_roles(raw)[0].values():
        for field, step, text in (("passenger_seats", 1, "offers 1 more seat"),
                                  ("max_detour_km", 2, "accepts 2 km more detour")):
            changed = dict(raw, employees=[dict(e, **{field: e[field] + step}) if e["id"] == d["id"] else e
                                           for e in raw["employees"]])
            best = qa.solve_optimal(changed)
            key = f"{d['name']} {text}"
            helps = best["matched"] > res["summary"]["accommodated"]
            if helps and key not in ideas:
                f.add("improvement_missing", raw, f"'{key}' would carry {best['matched']} but is not suggested")
            if key in ideas:
                i = ideas[key]
                if not helps:
                    f.add("improvement_bogus", raw, f"'{key}' suggested but does not help")
                elif (i["carried"], i["total_detour_km"]) != (best["matched"], best["total_detour_km"]):
                    f.add("improvement_numbers_wrong", raw, f"'{key}': says {i['carried']} carried / "
                          f"{i['total_detour_km']} km, truth {best['matched']} / {best['total_detour_km']} km")


def check_cancel(raw, data, res, rnd, seed, f):
    active = [r["driver_id"] for r in res["routes"]]
    sick = rnd.choice(active)
    try:
        new = app_cancel.cancel_driver(data, res, sick, seed=seed)
    except app.MatchingError as e:
        f.add("cancel_raises", raw, f"cancel {sick}: {e}", {"sick": sick})
        return
    before, after = export(res), export(new)
    # cancelled driver must have no route
    if sick in cars(new):
        f.add("cancel_driver_still_has_route", raw, f"{sick} listed", {"sick": sick})
    reduced = qa.without_drivers(raw, [sick])
    after_with_fares = dict(after, routes=[dict(r, fares_paise=route_fares(app_cancel.without_drivers(data, [sick]), r))
                                           for r in after["routes"]])
    for e in qa.validate(reduced, after_with_fares):
        f.add("cancel_hard_rule:" + re.sub(r"[A-Z]\d+", "X", e)[:40], raw, f"cancel {sick}: {e}", {"sick": sick})
    old, newc = qa._assignment(before), qa._assignment(after)
    for pid, did in old.items():
        if did == sick:
            continue
        if pid not in newc:
            f.add("cancel_bumps_seated_passenger", raw, f"cancel {sick}: {pid} lost seat in {did}", {"sick": sick})
        elif newc[pid] != did:
            f.add("cancel_moves_passenger_to_other_car", raw,
                  f"cancel {sick}: {pid} moved {did} -> {newc[pid]} (decision: everyone keeps their car)",
                  {"sick": sick, "before": cars(res), "after": cars(new)})
    stranded = [p for p, d in old.items() if d == sick]
    waiting = set(before["unmatched_passenger_ids"])
    gained = sorted(p for p in waiting if p in newc)
    if gained:
        left = [p for p in stranded if p not in newc]
        cat = ("cancel_waiting_passenger_takes_seat_while_stranded_left" if left
               else "cancel_waiting_passenger_takes_seat")
        f.add(cat, raw, f"cancel {sick}: previously unmatched {gained} seated; stranded {stranded}, "
              f"still unmatched {left}", {"sick": sick, "before": cars(res), "after": cars(new)})
    best = qa.solve_replan(raw, before, [sick])
    got = len([p for p in stranded if p in newc])
    if got < best["rehomed"]:
        f.add("cancel_rehomes_fewer_than_possible", raw,
              f"cancel {sick}: re-homed {got} of {stranded}, {best['rehomed']} possible keeping everyone's car",
              {"sick": sick, "before": cars(res), "after": cars(new)})
    # change list shown to the organiser
    ch = app_cancel.compare_plans(res, new)
    lost = sorted(p for p in old if p not in newc)
    if sorted(c["passenger_id"] for c in ch["lost_seat"]) != lost:
        f.add("change_list_lost_seat_wrong", raw, f"lost_seat {ch['lost_seat']} vs truth {lost}", {"sick": sick})
    gained_all = sorted(p for p in newc if p not in old)
    if sorted(c["passenger_id"] for c in ch["gained_seat"]) != gained_all:
        f.add("change_list_gained_seat_wrong", raw, f"gained {ch['gained_seat']} vs {gained_all}", {"sick": sick})
    for pid in new["unmatched_passenger_ids"]:
        if pid in stranded and "cancelled" not in new["unmatched_reasons"][pid]["text"]:
            f.add("cancel_reason_hides_cancellation", raw, f"{pid}: {new['unmatched_reasons'][pid]['text']}",
                  {"sick": sick})


def check_why_not(raw, data, res, rnd, seed, f):
    """The UI's 'why not this driver?' answer, for a random driver/passenger pair."""
    drivers, passengers = qa.split_roles(raw)
    office = raw["office"]["location"]
    did, pid = rnd.choice(sorted(drivers)), rnd.choice(sorted(passengers))
    text = app.why_not(data, res, did, pid, seed=seed)
    d, p = drivers[did], passengers[pid]
    legal = (qa.window_ok(d, p) and d["passenger_seats"] >= 1 and qa.detour(office, d, [p]) <= d["max_detour_km"])
    if pid in cars(res).get(did, ()):
        if "already rides" not in text:
            f.add("why_not_wrong:already_rides", raw, f"{did}/{pid}: {text}")
        return
    if not legal:
        if not text.startswith("Not allowed"):
            f.add("why_not_wrong:says_allowed", raw, f"{did}/{pid} is not legal alone but: {text}")
        return
    if not text.startswith("Allowed"):
        f.add("why_not_wrong:says_not_allowed", raw, f"{did}/{pid} is legal but: {text}")
        return
    forced = qa.solve_optimal(raw, pinned=(did, pid))
    m = re.search(r"cut the number of passengers carried from (\d+) to (\d+)", text)
    if m and (int(m.group(1)), int(m.group(2))) != (res["summary"]["accommodated"], forced["matched"]):
        f.add("why_not_numbers_wrong:carried", raw, f"{did}/{pid}: {text} truth -> {forced['matched']}")
    elif not m and forced["matched"] < res["summary"]["accommodated"]:
        f.add("why_not_hides_fewer_carried", raw, f"{did}/{pid}: forcing carries {forced['matched']}: {text}")
    m = re.search(r"raise total detour from (\d+) to (\d+) km", text)
    if m and int(m.group(2)) != forced["total_detour_km"]:
        f.add("why_not_numbers_wrong:detour", raw, f"{did}/{pid}: {text} truth {forced['total_detour_km']} km")


def check_second_cancel(raw, data, res, rnd, seed, f):
    """Cancel two drivers one after the other (UI: cancel, approve, cancel again)."""
    active = [r["driver_id"] for r in res["routes"]]
    if len(active) < 2:
        return
    first, second = rnd.sample(active, 2)
    mid = app_cancel.cancel_driver(data, res, first, seed=seed)
    try:
        end = app_cancel.cancel_driver(data, mid, second, seed=seed)
    except app.MatchingError as e:
        f.add("second_cancel_raises", raw, f"{first} then {second}: {e}")
        return
    if set(end["cancelled_driver_ids"]) != {first, second} or {first, second} & set(cars(end)):
        f.add("second_cancel_driver_back", raw, f"{first},{second}: routes {list(cars(end))}")
    reduced = qa.without_drivers(raw, [first, second])
    for e in qa.validate(reduced, export(end)):
        f.add("second_cancel_hard_rule", raw, f"{first},{second}: {e}")
    m_before, m_end = qa._assignment(export(mid)), qa._assignment(export(end))
    for pid, did in m_before.items():
        if did != second and pid not in m_end:
            f.add("second_cancel_bumps_seated", raw, f"{first},{second}: {pid} lost seat in {did}")


def random_history(rnd, raw):
    drivers, passengers = qa.split_roles(raw)
    return {"days": rnd.randint(1, 5),
            "passenger_missed": {p: rnd.randint(0, 3) for p in passengers if rnd.random() < 0.5},
            "driver_detour_km": {d: rnd.randint(0, 20) for d in drivers if rnd.random() < 0.5},
            "driver_passengers": {d: rnd.randint(0, 6) for d in drivers if rnd.random() < 0.5}}


def check_history_modes(raw, data, opt, rnd, seed, f):
    """Fairness history and 'take turns' must never reduce passengers carried or break rules."""
    hist = random_history(rnd, raw)
    for take_turns in (False, True):
        res = app.generate_carpools(data, history=hist, seed=seed, take_turns=take_turns)
        exp = export(res)
        for e in qa.validate(raw, exp):
            f.add(f"history_hard_rule:take_turns={take_turns}", raw, e, {"history": hist})
        m = qa.metrics(raw, exp)
        if m["matched"] != opt["matched"]:
            f.add(f"history_fewer_passengers:take_turns={take_turns}", raw,
                  f"{m['matched']} vs best {opt['matched']}", {"history": hist})
        elif not take_turns and m["total_detour_km"] != opt["total_detour_km"]:
            f.add("history_more_detour_in_best_experience_mode", raw,
                  f"{m['total_detour_km']} vs best {opt['total_detour_km']} km", {"history": hist})


def run_one(raw, rnd, f, checks):
    seed = rnd.choice(["", "2026-12-22", "x"])
    data = normalize_dataset(raw)
    res = app.generate_carpools(data, seed=seed)
    exp = export(res)
    exp["routes"] = [dict(r, fares_paise=route_fares(data, r)) for r in exp["routes"]]
    for e in qa.validate(raw, exp):
        f.add("hard_rule:" + re.sub(r"[A-Z]\d+", "X", e)[:40], raw, e)
    m = qa.metrics(raw, exp)
    opt = qa.solve_optimal(raw)
    if m["matched"] != opt["matched"]:
        f.add("not_max_passengers", raw, f"app {m['matched']} vs best {opt['matched']}")
    elif m["total_detour_km"] != opt["total_detour_km"]:
        f.add("not_min_detour", raw, f"app {m['total_detour_km']} vs best {opt['total_detour_km']}")
    s = res["summary"]
    if (s["accommodated"], s["unmatched"], s["total_detour_km"]) != (m["matched"], m["unmatched"],
                                                                     m["total_detour_km"]):
        f.add("summary_wrong", raw, f"summary {s} vs {m}")
    again = app.generate_carpools(data, seed=seed)
    if cars(again) != cars(res):
        f.add("nondeterministic", raw, f"{cars(res)} vs {cars(again)}")
    shuffled = dict(raw, employees=rnd.sample(raw["employees"], len(raw["employees"])))
    res_sh = app.generate_carpools(normalize_dataset(shuffled), seed=seed)
    if cars(res_sh) != cars(res):
        f.add("depends_on_file_order", raw, f"{cars(res)} vs shuffled {cars(res_sh)}",
              {"shuffled": shuffled, "seed": seed})
    if "reasons" in checks:
        check_reasons(raw, data, res, opt["matched"], f)
    if "improvements" in checks and res["unmatched_passenger_ids"]:
        check_improvements(raw, data, res, f)
    if "cancel" in checks and res["routes"]:
        check_cancel(raw, data, res, rnd, seed, f)
        check_second_cancel(raw, data, res, rnd, seed, f)
    if "why_not" in checks and res["routes"]:
        check_why_not(raw, data, res, rnd, seed, f)
    if "history" in checks:
        check_history_modes(raw, data, opt, rnd, seed, f)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rnd = random.Random(seed)
    f = Findings()
    t0 = time.time()
    crashes = 0
    for i in range(n):
        raw = random_dataset(rnd)
        try:
            run_one(raw, rnd, f, {"reasons", "improvements", "cancel", "why_not", "history"})
        except Exception as e:  # noqa: BLE001 - a crash is a finding
            crashes += 1
            f.add(f"crash:{type(e).__name__}", raw, repr(e)[:200])
    out = os.path.join(HERE, "fuzz_findings")
    os.makedirs(out, exist_ok=True)
    print(f"{n} random datasets in {time.time() - t0:.0f}s, {len(f.found)} defect categories, {crashes} crashes")
    for cat, (size, raw, detail, extra) in sorted(f.found.items()):
        name = re.sub(r"[^A-Za-z0-9_]+", "_", cat)
        with open(os.path.join(out, f"{name}.json"), "w") as fh:
            json.dump({"category": cat, "detail": detail, **extra, "dataset": raw}, fh, indent=2, default=str)
        print(f"- {cat}  [{size} people]  {detail}")
    return 1 if f.found else 0


if __name__ == "__main__":
    sys.exit(main())

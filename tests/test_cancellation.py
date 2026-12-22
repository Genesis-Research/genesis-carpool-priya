import copy
import itertools
import random

import pytest

from cancellation import (cancel_driver, compare_plans, improvements_after_cancel, why_not_after_cancel,
                          without_drivers)
from history import History
from matcher import MatchingError, arrival_ok, distance, generate_carpools, split_roles
from test_matcher import cars, check_hard_rules, driver, pune, rider, world


def seats(plan):
    return {p: d for d, order in cars(plan).items() for p in order}


def brute_force(data, kept, displaced, history, take_turns):
    """Best score by trying every assignment, sharing no solver code."""
    drivers, riders = split_roles(data)
    km, load, missed = (history[k] for k in ("driver_detour_km", "driver_passengers", "passenger_missed"))
    options = []
    for d in drivers:
        table = []
        for k in range(d["passenger_seats"] + 1):
            for grp in itertools.combinations(riders, k):
                if not all(arrival_ok(d, p) for p in grp):
                    continue
                scores = []
                for order in itertools.permutations(grp):
                    pts = [d["location"], *(p["location"] for p in order), data["office"]]
                    legs = list(map(distance, pts, pts[1:]))
                    scores.append((sum(legs), sum(i * leg for i, leg in enumerate(legs))))
                length, ride = min(scores)
                detour = length - distance(d["location"], data["office"])
                if detour <= d["max_detour_km"]:
                    alone = sum(distance(p["location"], data["office"]) for p in grp)
                    table.append(({p["id"] for p in grp}, detour, ride - alone))
        options.append(table)
    best = None
    for pick in itertools.product(*options):
        seat = {p: d["id"] for d, (g, _, _) in zip(drivers, pick) for p in g}
        if len(seat) != sum(len(g) for g, _, _ in pick) or not kept.keys() <= seat.keys():
            continue
        detour, extra = sum(x[1] for x in pick), sum(x[2] for x in pick)
        owed = -sum(missed[p] for p in seat)
        score = (-len(seat), sum(seat[p] != d for p, d in kept.items()), -len(displaced & seat.keys()),
                 *((owed, detour, extra) if take_turns else (detour, extra, owed)),
                 sum((km[d["id"]] + x[1]) ** 2 for d, x in zip(drivers, pick)),
                 sum((load[d["id"]] + len(x[0])) ** 2 for d, x in zip(drivers, pick)))
        best = min(best or score, score)
    return best


@pytest.mark.parametrize("n", range(80))
def test_matches_brute_force_with_protected_seats(n):
    rng = random.Random(1000 + n)
    spot = lambda: (rng.randint(4, 16), rng.randint(4, 16))
    times = ["09:00", "09:15", "09:30"]
    ds = [driver(f"D{i}", *spot(), rng.randint(1, 3), rng.choice(times), rng.randint(2, 9)) for i in range(4)]
    rs = [rider(f"P{i}", *spot(), *sorted(rng.choices(times, k=2))) for i in range(6)]
    data = world(*ds, *rs)
    history = {"driver_detour_km": {d["id"]: rng.randint(0, 9) for d in ds},
               "driver_passengers": {d["id"]: rng.randint(0, 9) for d in ds},
               "passenger_missed": {r["id"]: rng.randint(0, 3) for r in rs}}
    take_turns = rng.random() < 0.5
    plan = generate_carpools(data, history, "s", take_turns)
    waiting = set()
    # Two cancellations in a row, busiest driver first.
    for _ in range(2):
        gone = max(plan["routes"], key=lambda r: len(r["pickup_order"]))["driver_id"]
        old = seats(plan)
        snapshot = copy.deepcopy(plan)
        new = cancel_driver(data, plan, gone, history, "s", take_turns)
        assert plan == snapshot
        active = without_drivers(data, new["cancelled_driver_ids"])
        check_hard_rules(active, new)
        assert gone not in cars(new)
        assert set(new["unmatched_reasons"]) == set(new["unmatched_passenger_ids"])

        kept = {p: d for p, d in old.items() if d != gone}
        waiting = (waiting | {p for p, d in old.items() if d == gone}) - kept.keys()
        now, s = seats(new), new["summary"]
        assert (-len(now), sum(now[p] != d for p, d in kept.items()), -len(waiting & now.keys()),
                *((-s["missed_rides_repaid"], s["total_detour_km"], s["extra_km"]) if take_turns
                  else (s["total_detour_km"], s["extra_km"], -s["missed_rides_repaid"])),
                sum((history["driver_detour_km"][r["driver_id"]] + r["detour_km"]) ** 2 for r in new["routes"]),
                sum((history["driver_passengers"][r["driver_id"]] + len(r["pickup_order"])) ** 2
                    for r in new["routes"]),
                ) == brute_force(active, kept, waiting, history, take_turns)
        plan = new


def test_meera_cancels():
    data = pune()
    before = generate_carpools(data, seed="2026-12-22")
    after = cancel_driver(data, before, "D02", seed="2026-12-22")
    check_hard_rules(without_drivers(data, ["D02"]), after)
    assert after["summary"]["accommodated"] == 15
    assert after["summary"]["total_detour_km"] == 6
    assert after["cancelled_driver_ids"] == ["D02"]
    change = compare_plans(before, after)
    assert [c["passenger_id"] for c in change["lost_seat"]] == ["P03", "P04", "P05"]
    assert not change["changed_car"] and not change["gained_seat"] and not change["new_routes"]
    for pid in ("P03", "P04", "P05"):
        assert after["unmatched_reasons"][pid]["text"].startswith("Was riding with Meera, who cancelled.")
    assert after["unmatched_reasons"]["P04"]["code"] == "no_reachable_driver"


def test_kavya_cancels_and_diya_keeps_the_seat():
    data = pune()
    before = generate_carpools(data, seed="2026-12-22")
    after = cancel_driver(data, before, "D08", seed="2026-12-22")
    # Re-optimising from scratch would carry 17, but only by leaving Diya out.
    assert generate_carpools(without_drivers(data, ["D08"]))["summary"]["accommodated"] == 17
    assert after["summary"]["accommodated"] == 16
    assert seats(after)["P02"] == "D01"
    assert "take a seat from someone who already had one" in after["unmatched_reasons"]["P06"]["text"]


def test_passenger_changes_car_when_that_seats_one_more():
    # C can only ride with A. A is full, but its rider also fits in B.
    data = world(driver("A", 0, 10, seats=1), driver("B", 0, 10, seats=1, at="09:15"),
                 driver("X", 0, 10, seats=1), rider("P", 2, 10, "09:15", "09:30"),
                 rider("C", 4, 10, "09:30", "09:30"))
    before = {**generate_carpools(data), "routes": [
        {**r, "pickup_order": {"A": ["P"], "B": [], "X": ["C"]}[r["driver_id"]]}
        for r in generate_carpools(data)["routes"]]}
    after = cancel_driver(data, before, "X")
    assert cars(after) == {"A": ["C"], "B": ["P"]}
    change = compare_plans(before, after)
    assert {c["passenger_id"]: (c["from"], c["to"]) for c in change["changed_car"]} == {
        "P": ("A", "B"), "C": ("X", "A")}
    assert [r["driver_id"] for r in change["new_routes"]] == ["A", "B"]


def test_nobody_moves_just_to_save_detour():
    data = world(driver("A", 0, 10), driver("B", 0, 12), driver("X", 20, 10), rider("P", 2, 12))
    plan = generate_carpools(data)
    plan["routes"] = [{**r, "pickup_order": ["P"] if r["driver_id"] == "A" else []} for r in plan["routes"]]
    after = cancel_driver(data, plan, "X")
    assert cars(after) == {"A": ["P"], "B": []}
    text = why_not_after_cancel(without_drivers(data, ["X"]), after, "B", "P")
    assert "1 instead of 0 other passengers changing car" in text


def test_cancelled_drivers_passenger_comes_before_someone_who_had_no_seat():
    # Before: X carries R and A drives alone. R costs A more detour than N, yet R goes first.
    data = world(driver("A", 0, 10, seats=1), driver("X", 0, 10, seats=1), rider("R", 2, 12), rider("N", 2, 10))
    plan = generate_carpools(data)
    plan["routes"] = [{**r, "pickup_order": ["R"] if r["driver_id"] == "X" else []} for r in plan["routes"]]
    after = cancel_driver(data, plan, "X")
    assert cars(after) == {"A": ["R"]}
    assert "whose driver cancelled" in after["unmatched_reasons"]["N"]["text"]


def test_cancelling_an_empty_car_changes_nothing_else():
    data = world(driver("A", 0, 10), driver("X", 10, 20, at="11:00"), rider("P", 2, 10))
    before = generate_carpools(data)
    after = cancel_driver(data, before, "X")
    assert not any(compare_plans(before, after).values())


def test_last_driver_cancels():
    data = world(driver("X", 0, 10), rider("P", 2, 10))
    after = cancel_driver(data, generate_carpools(data), "X")
    assert after["routes"] == [] and after["unmatched_passenger_ids"] == ["P"]


@pytest.mark.parametrize("who", ["P01", "nobody", "D02"])
def test_only_active_drivers_can_cancel(who):
    data = pune()
    plan = cancel_driver(data, generate_carpools(data), "D02")
    with pytest.raises(MatchingError):
        cancel_driver(data, plan, who)


def test_improvements_keep_seats_protected():
    data = pune()
    plan = cancel_driver(data, generate_carpools(data, seed="2026-12-22"), "D08", seed="2026-12-22")
    ideas = improvements_after_cancel(without_drivers(data, ["D08"]), plan)
    assert ideas and all(i["carried"] > 16 for i in ideas)
    # An unrelated driver must not be listed just because a full re-optimise carries 17.
    assert "Aditya offers 1 more seat" not in [i["change"] for i in ideas]


def test_saved_day_drops_the_cancelled_driver(tmp_path):
    data = pune()
    plan = cancel_driver(data, generate_carpools(data), "D02")
    history = History(tmp_path / "history.json")
    history.confirm("2026-12-22", data, plan)
    totals = history.totals(data, "2026-12-23")
    assert "D02" not in totals["driver_detour_km"]
    assert totals["passenger_missed"]["P04"] == 1

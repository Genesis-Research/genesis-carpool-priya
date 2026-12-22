import itertools
import json
import random
from pathlib import Path

import pytest

from dataset import normalize_dataset
from matcher import arrival_ok, distance, generate_carpools, improvements, split_roles, why_not

ROOT = Path(__file__).parent.parent
OFFICE = {"x": 10, "y": 10}


def driver(id, x, y, seats=3, at="09:30", limit=4):
    return {"id": id, "name": id, "locality": "A", "role": "driver", "location": {"x": x, "y": y},
            "passenger_seats": seats, "arrival_time": at, "max_detour_km": limit}


def rider(id, x, y, a="09:00", b="10:00"):
    return {"id": id, "name": id, "locality": "A", "role": "passenger", "location": {"x": x, "y": y},
            "arrival_earliest": a, "arrival_latest": b}


def world(*people):
    return {"office": OFFICE, "employees": list(people)}


def cars(result):
    return {r["driver_id"]: r["pickup_order"] for r in result["routes"]}


def pune():
    return normalize_dataset(json.loads((ROOT / "employees.json").read_text()))


def check_hard_rules(data, result):
    people = {e["id"]: e for e in data["employees"]}
    placed = list(result["unmatched_passenger_ids"])
    for r in result["routes"]:
        d, order = people[r["driver_id"]], r["pickup_order"]
        placed += order
        assert len(order) <= d["passenger_seats"]
        assert all(arrival_ok(d, people[p]) for p in order)
        def length(seq):
            pts = [d["location"], *(people[p]["location"] for p in seq), data["office"]]
            return sum(map(distance, pts, pts[1:]))
        direct = distance(d["location"], data["office"])
        assert r["route_distance_km"] == length(order) == min(map(length, itertools.permutations(order)))
        assert r["detour_km"] == length(order) - direct <= d["max_detour_km"]
    assert sorted(placed) == sorted(p["id"] for p in split_roles(data)[1])


def brute_force(data, history, take_turns):
    """Best score by trying literally every assignment, sharing no solver code."""
    drivers, riders = split_roles(data)
    km, load, missed = (history[k] for k in ("driver_detour_km", "driver_passengers", "passenger_missed"))
    options = []
    for d in drivers:
        table = {}
        for k in range(d["passenger_seats"] + 1):
            for grp in itertools.combinations(riders, k):
                if not all(arrival_ok(d, p) for p in grp):
                    continue
                best = None
                for order in itertools.permutations(grp):
                    pts = [d["location"], *(p["location"] for p in order), data["office"]]
                    legs = list(map(distance, pts, pts[1:]))
                    score = (sum(legs), sum(i * leg for i, leg in enumerate(legs)))
                    best = min(best or score, score)
                alone = sum(distance(p["location"], data["office"]) for p in grp)
                detour = best[0] - distance(d["location"], data["office"])
                if detour <= d["max_detour_km"]:
                    table[frozenset(p["id"] for p in grp)] = (detour, best[1] - alone)
        options.append(table)
    found = []
    for pick in itertools.product(*options):
        seated = [p for g in pick for p in g]
        if len(seated) != len(set(seated)):
            continue
        det = [t[g][0] for t, g in zip(options, pick)]
        found.append((
            -len(seated), sum(det), -sum(missed.get(p, 0) for p in seated),
            sum((km.get(d["id"], 0) + x) ** 2 for d, x in zip(drivers, det)),
            sum((load.get(d["id"], 0) + len(g)) ** 2 for d, g in zip(drivers, pick)),
            sum(t[g][1] for t, g in zip(options, pick))))
    return min(found, key=lambda f: (f[0], f[2], f[1], f[5], f[3], f[4]) if take_turns
               else (f[0], f[1], f[5], f[2], f[3], f[4]))


@pytest.mark.parametrize("n", range(150))
def test_matches_brute_force_on_every_goal(n):
    rng = random.Random(n)
    spot = lambda: (rng.randint(4, 16), rng.randint(4, 16))
    times = ["09:00", "09:15", "09:30"]
    ds = [driver(f"D{i}", *spot(), rng.randint(0, 3), rng.choice(times), rng.randint(0, 8)) for i in range(3)]
    rs = [rider(f"P{i}", *spot(), *sorted(rng.choices(times, k=2))) for i in range(6)]
    data = world(*ds, *rs)
    history = {"driver_detour_km": {d["id"]: rng.randint(0, 9) for d in ds},
               "driver_passengers": {d["id"]: rng.randint(0, 9) for d in ds},
               "passenger_missed": {r["id"]: rng.randint(0, 3) for r in rs}}
    take_turns = rng.random() < 0.6
    result = generate_carpools(data, history, "s", take_turns)
    check_hard_rules(data, result)

    people = {e["id"]: e for e in data["employees"]}
    ride = 0
    for r in result["routes"]:
        pts = [people[i]["location"] for i in [r["driver_id"], *r["pickup_order"]]] + [OFFICE]
        ride += sum(i * leg for i, leg in enumerate(map(distance, pts, pts[1:])))
    seated = [p for o in cars(result).values() for p in o]
    ride -= sum(distance(people[p]["location"], OFFICE) for p in seated)
    assert ride == result["summary"]["extra_km"]
    score = (-len(seated), result["summary"]["total_detour_km"],
             -sum(history["passenger_missed"][p] for p in seated),
             sum((history["driver_detour_km"][r["driver_id"]] + r["detour_km"]) ** 2 for r in result["routes"]),
             sum((history["driver_passengers"][r["driver_id"]] + len(r["pickup_order"])) ** 2 for r in result["routes"]),
             ride)
    assert score == brute_force(data, history, take_turns)


def test_pune_dataset():
    data = pune()
    result = generate_carpools(data, seed="2026-12-22")
    check_hard_rules(data, result)
    assert result["summary"]["accommodated"] == 18
    assert result["summary"]["total_detour_km"] == 8


# ---- hard rules at their edges

def test_window_includes_both_ends():
    data = world(driver("D1", 0, 10), rider("P1", 2, 10, "09:30", "09:45"),
                 rider("P2", 4, 10, "09:00", "09:30"), rider("P3", 5, 10, "09:31", "09:45"))
    assert cars(generate_carpools(data)) == {"D1": ["P1", "P2"]}


def test_detour_exactly_at_limit_is_allowed_and_one_over_is_not():
    assert generate_carpools(world(driver("D1", 0, 10, limit=4), rider("P1", 5, 12)))["summary"]["accommodated"] == 1
    assert generate_carpools(world(driver("D1", 0, 10, limit=3), rider("P1", 5, 12)))["summary"]["accommodated"] == 0


def test_seats_are_respected_including_zero():
    riders = [rider(f"P{i}", i, 10) for i in range(1, 5)]
    assert generate_carpools(world(driver("D1", 0, 10, seats=2), *riders))["summary"]["accommodated"] == 2
    assert generate_carpools(world(driver("D1", 0, 10, seats=0), *riders))["summary"]["accommodated"] == 0


def test_empty_sides():
    only_riders = generate_carpools(world(rider("P1", 1, 1)))
    assert only_riders["unmatched_reasons"]["P1"]["code"] == "no_driver_in_window"
    assert cars(generate_carpools(world(driver("D1", 1, 1)))) == {"D1": []}
    assert generate_carpools(world())["summary"]["passengers"] == 0


def test_same_location_as_driver_or_office():
    data = world(driver("D1", 5, 5, limit=0), rider("P1", 5, 5), rider("P2", 10, 10))
    assert cars(generate_carpools(data)) == {"D1": ["P1", "P2"]}


def test_more_passengers_beats_less_detour():
    # Carrying P1 alone costs 0 km; carrying both costs 4 km.
    data = world(driver("D1", 0, 10, limit=4), rider("P1", 5, 10), rider("P2", 5, 12))
    result = generate_carpools(data)
    assert result["summary"]["accommodated"] == 2 and result["summary"]["total_detour_km"] == 4


# ---- the unfairness scenarios

def test_repeated_detours_rotate_between_drivers():
    # Either driver can take P1 at the same detour.
    data = world(driver("D1", 0, 10), driver("D2", 0, 10), rider("P1", 5, 11))
    for loaded, other in (("D1", "D2"), ("D2", "D1")):
        result = generate_carpools(data, {"driver_detour_km": {loaded: 2}})
        assert cars(result) == {loaded: [], other: ["P1"]}


def test_detours_are_balanced_on_a_single_day():
    # P1 up 1, P2 down 1: 2 km each if split, 4 km for one driver if shared.
    data = world(driver("D1", 0, 10), driver("D2", 0, 10), rider("P1", 5, 11), rider("P2", 5, 9))
    assert [r["detour_km"] for r in generate_carpools(data)["routes"]] == [2, 2]


def test_passengers_are_shared_between_drivers():
    data = world(driver("D1", 0, 10), driver("D2", 0, 10), rider("P1", 3, 10), rider("P2", 5, 10))
    assert sorted(map(len, cars(generate_carpools(data)).values())) == [1, 1]


def test_left_out_passenger_goes_first_when_costs_tie():
    data = world(driver("D1", 0, 10, seats=1), rider("P1", 3, 10), rider("P2", 5, 10))
    for p in ("P1", "P2"):
        assert cars(generate_carpools(data, {"passenger_missed": {p: 1}})) == {"D1": [p]}


def test_left_out_passenger_outranks_detour_only_when_taking_turns():
    data = world(driver("D1", 0, 10, seats=1), rider("NEAR", 5, 10), rider("FAR", 5, 11))
    past = {"passenger_missed": {"FAR": 3}}
    assert cars(generate_carpools(data, past, take_turns=True)) == {"D1": ["FAR"]}
    assert cars(generate_carpools(data, past)) == {"D1": ["NEAR"]}
    assert cars(generate_carpools(data)) == {"D1": ["NEAR"]}  # nobody left out before


def test_turns_never_reduce_the_number_carried():
    # Seating FAR would use the whole detour limit and leave no room for the others.
    data = world(driver("D1", 0, 10, limit=4), rider("P1", 5, 11), rider("P2", 5, 12), rider("FAR", 5, 8))
    result = generate_carpools(data, {"passenger_missed": {"FAR": 99}}, take_turns=True)
    assert cars(result)["D1"] and "FAR" in result["unmatched_passenger_ids"]
    assert result["summary"]["accommodated"] == 2


def test_equally_short_routes_pick_up_the_nearer_passenger_last():
    # Both orders are 10 km only when each stop is on the way; ties favour less time in the car.
    data = world(driver("D1", 10, 10, limit=20), rider("NEAR", 11, 10), rider("FAR", 15, 10))
    assert cars(generate_carpools(data)) == {"D1": ["FAR", "NEAR"]}


def test_result_does_not_depend_on_file_order():
    data = pune()
    expected = generate_carpools(data, seed="x")
    for n in range(5):
        shuffled = {**data, "employees": random.Random(n).sample(data["employees"], len(data["employees"]))}
        assert cars(generate_carpools(shuffled, seed="x")) == cars(expected)


def test_ties_do_not_favour_the_first_id():
    data = world(driver("D1", 0, 10), driver("D2", 0, 10), rider("P1", 5, 10))
    wins = sum(bool(cars(generate_carpools(data, seed=str(i)))["D1"]) for i in range(200))
    assert 70 < wins < 130


# ---- explanations

def test_unmatched_reasons():
    data = world(driver("D1", 0, 10, seats=1), rider("P1", 5, 10), rider("P2", 5, 11),
                 rider("LATE", 5, 10, "11:00", "11:30"), rider("FAR", 5, 30))
    reasons = generate_carpools(data)["unmatched_reasons"]
    assert {k: v["code"] for k, v in reasons.items()} == {
        "P2": "outcompeted", "LATE": "no_driver_in_window", "FAR": "no_reachable_driver"}
    assert "from 0 to 2 km" in reasons["P2"]["text"]


def test_why_not():
    data = world(driver("D1", 0, 10), driver("D2", 0, 8), driver("D3", 0, 10, at="11:00"),
                 driver("D4", 0, 10, limit=1), rider("P1", 5, 11))
    result = generate_carpools(data)
    assert why_not(data, result, "D1", "P1") == "P1 already rides with D1."
    assert "equally good" in why_not(data, result, "D2", "P1") or "raise" in why_not(data, result, "D2", "P1")
    assert why_not(data, result, "D3", "P1").startswith("Not allowed: arrives")
    assert why_not(data, result, "D4", "P1") == "Not allowed: detour too long (2 km, limit 1 km)."


def test_reason_names_fairness_when_fairness_decided():
    data = world(driver("D1", 0, 10, seats=1), rider("NEAR", 5, 10), rider("FAR", 5, 11))
    past = {"passenger_missed": {"FAR": 3}}
    result = generate_carpools(data, past, take_turns=True)
    assert "missed more rides" in result["unmatched_reasons"]["NEAR"]["text"]
    assert "missed more rides" in why_not(data, result, "D1", "NEAR", past, take_turns=True)


def test_improvements_on_pune_data():
    data = pune()
    ideas = improvements(data, generate_carpools(data)["summary"])
    assert {i["change"] for i in ideas} == {
        "Nikhil offers 1 more seat", "Rohan offers 1 more seat",
        "Aarav accepts 2 km more detour", "Priya accepts 2 km more detour"}
    assert all(i["carried"] == 19 for i in ideas)

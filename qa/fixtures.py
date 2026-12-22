"""Edge-case datasets with hand-worked expected outcomes.

Run `python3 qa/fixtures.py` to (re)write them to qa/fixtures/*.json so they can
also be loaded manually in the app's UI. Office is at (10,10) unless stated.

Each fixture: name -> (dataset, expectations)
  expectations keys (all optional):
    matched           exact number of passengers that should be carried (team goal: max)
    total_detour_km   exact minimum total detour at that match count
    must_match        passenger ids that must be in some car
    must_not_match    passenger ids that must be unmatched in ANY valid answer
    pickup_order      {driver_id: [ids]} exact order required
    fares             {driver_id: {employee_id: paise}} exact fares_paise expected
    total_cost_paise  exact total cost of all routes
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
OFFICE = {"name": "Test office", "location": {"x": 10, "y": 10}}
LINE_OFFICE = {"name": "Line office", "location": {"x": 10, "y": 0}}


def drv(i, x, y, seats=3, at="09:00", det=4):
    return {"id": i, "name": i, "area": "T", "location": {"x": x, "y": y}, "role": "driver",
            "passenger_seats": seats, "arrival_time": at, "max_detour_km": det}


def pax(i, x, y, early="08:30", late="09:30"):
    return {"id": i, "name": i, "area": "T", "location": {"x": x, "y": y}, "role": "passenger",
            "arrival_earliest": early, "arrival_latest": late}


def ds(name, *emps, office=OFFICE):
    return {"name": name, "office": office, "employees": list(emps)}


FIXTURES = {
    # --- arrival window boundaries (inclusive endpoints) ---
    "F01_window_latest_endpoint": (
        ds("F01", drv("D1", 0, 10, seats=1, at="09:00", det=0), pax("P1", 5, 10, "08:30", "09:00")),
        {"matched": 1, "must_match": ["P1"]}),
    "F02_window_earliest_endpoint": (
        ds("F02", drv("D1", 0, 10, seats=1, at="09:00", det=0), pax("P1", 5, 10, "09:00", "09:30")),
        {"matched": 1, "must_match": ["P1"]}),
    "F03_window_miss_by_one_minute": (
        ds("F03", drv("D1", 0, 10, seats=2, at="09:00", det=10),
           pax("P1", 5, 10, "09:01", "09:30"), pax("P2", 5, 10, "08:00", "08:59")),
        {"matched": 0, "must_not_match": ["P1", "P2"]}),
    "F04_zero_length_window": (
        ds("F04", drv("D1", 0, 10, seats=2, at="09:30", det=0),
           pax("P1", 3, 10, "09:30", "09:30"), pax("P2", 6, 10, "09:29", "09:29")),
        {"matched": 1, "must_match": ["P1"], "must_not_match": ["P2"]}),

    # --- detour limit (equality allowed) ---
    # D1 (0,10) -> P1 (5,12) -> office = 7 + 7 = 14 vs direct 10 => detour 4
    "F05_detour_equal_to_limit": (
        ds("F05", drv("D1", 0, 10, seats=1, det=4), pax("P1", 5, 12)),
        {"matched": 1, "total_detour_km": 4, "must_match": ["P1"]}),
    "F06_detour_over_limit_by_one": (
        ds("F06", drv("D1", 0, 10, seats=1, det=3), pax("P1", 5, 12)),
        {"matched": 0, "must_not_match": ["P1"]}),
    # passenger behind the driver (away from office): (5,10)->(2,10)->(10,10) = 3+8 = 11 vs 5 => detour 6
    "F07_passenger_behind_driver": (
        ds("F07", drv("D1", 5, 10, seats=2, det=5), pax("P1", 2, 10)),
        {"matched": 0, "must_not_match": ["P1"]}),
    # Manhattan: a pickup inside the driver-office rectangle costs 0 detour even if not on a straight line
    "F08_zero_detour_inside_rectangle": (
        ds("F08", drv("D1", 0, 0, seats=1, det=0), pax("P1", 3, 7)),
        {"matched": 1, "total_detour_km": 0, "must_match": ["P1"]}),

    # --- seats ---
    "F09_zero_seat_driver": (
        ds("F09", drv("D1", 0, 10, seats=0, det=10), pax("P1", 5, 10)),
        {"matched": 0, "must_not_match": ["P1"]}),
    "F10_capacity_limit": (
        ds("F10", drv("D1", 0, 10, seats=2, det=0),
           pax("P1", 2, 10), pax("P2", 4, 10), pax("P3", 6, 10)),
        {"matched": 2, "total_detour_km": 0}),

    # --- pickup order ---
    # Only near-then-far (P2 then P1) keeps detour 0; P1-then-P2 = detour 6 > limit 0.
    "F11_pickup_order_matters": (
        ds("F11", drv("D1", 0, 10, seats=2, det=0), pax("P1", 6, 10), pax("P2", 3, 10)),
        {"matched": 2, "total_detour_km": 0, "pickup_order": {"D1": ["P2", "P1"]}}),

    # --- optimisation traps (greedy fails) ---
    # P_SHARED fits both drivers at 0 detour; P_ONLY fits only D2 (detour 2). Optimum: D1<-P_SHARED, D2<-P_ONLY.
    # A greedy "each driver takes their lowest-detour passenger", D2 first, strands P_ONLY.
    "F12_greedy_trap": (
        ds("F12", drv("D2", 0, 11, seats=1, det=2), drv("D1", 0, 10, seats=1, det=2),
           pax("P_SHARED", 5, 10), pax("P_ONLY", 3, 12)),
        {"matched": 2, "total_detour_km": 2, "must_match": ["P_SHARED", "P_ONLY"]}),
    # Time windows split passengers between two co-located drivers
    "F13_window_drives_assignment": (
        ds("F13", drv("D1", 0, 10, seats=1, at="09:00", det=0), drv("D2", 0, 10, seats=1, at="10:00", det=0),
           pax("P_EARLY", 5, 10, "08:45", "09:15"), pax("P_LATE", 5, 10, "09:45", "10:15")),
        {"matched": 2, "pickup_order": {"D1": ["P_EARLY"], "D2": ["P_LATE"]}}),

    # --- degenerate datasets ---
    "F14_no_drivers": (
        ds("F14", pax("P1", 5, 10), pax("P2", 6, 10)),
        {"matched": 0, "must_not_match": ["P1", "P2"]}),
    "F15_no_passengers": (
        ds("F15", drv("D1", 0, 10), drv("D2", 3, 3)),
        {"matched": 0, "total_detour_km": 0}),
    "F16_colocated_points": (
        ds("F16", drv("D1", 0, 10, seats=2, det=0), pax("P_AT_DRIVER_HOME", 0, 10), pax("P_AT_OFFICE", 10, 10)),
        {"matched": 2, "total_detour_km": 0}),
    "F17_driver_lives_at_office": (
        ds("F17", drv("D1", 10, 10, seats=1, det=2), pax("P1", 11, 10)),
        {"matched": 1, "total_detour_km": 2, "must_match": ["P1"]}),
    "F18_everyone_same_spot": (
        ds("F18", drv("D1", 4, 4, seats=2, det=0), drv("D2", 4, 4, seats=2, det=0), drv("D3", 4, 4, seats=2, det=0),
           *[pax(f"P{i}", 4, 4) for i in range(1, 7)]),
        {"matched": 6, "total_detour_km": 0}),
    # IDs must not be parsed by prefix: role decides who drives
    "F19_nonstandard_ids": (
        ds("F19", drv("emp-007", 0, 10, seats=1, det=0), pax("X", 5, 10), pax("D99", 6, 10)),
        {"matched": 1}),
    # office somewhere else + extra unknown fields must be tolerated
    "F20_other_office_extra_fields": (
        {"name": "F20", "office": {"name": "Elsewhere", "location": {"x": 0, "y": 0}}, "version": 2,
         "employees": [dict(drv("D1", 5, 5, seats=1, det=0), phone="x"), dict(pax("P1", 2, 3), phone="y")]},
        {"matched": 1, "must_match": ["P1"]}),

    # --- Change request: fair cost sharing (₹8/km = 800 paise/km). Office at (10,0). ---
    # Each fixture forces a single legal plan (detour 0), so the fares are exact.
    "FA01_customer_example": (
        ds("FA01", drv("D1", 0, 0, seats=1, det=0), pax("P1", 5, 0), office=LINE_OFFICE),
        {"matched": 1, "fares": {"D1": {"D1": 6000, "P1": 2000}}, "total_cost_paise": 8000}),
    # last leg 1 km shared by 3 -> 800/3 = 266 r 2 -> D1, P1 get 267 (ID order), P2 gets 266
    "FA02_leftover_paise_by_id": (
        ds("FA02", drv("D1", 0, 0, seats=2, det=0), pax("P1", 8, 0), pax("P2", 9, 0), office=LINE_OFFICE),
        {"matched": 2, "fares": {"D1": {"D1": 7067, "P1": 667, "P2": 266}}, "total_cost_paise": 8000}),
    # leftover goes by ID order, NOT pickup order and NOT driver-first: A and B get the extra paise
    "FA03_leftover_id_order_not_pickup_order": (
        ds("FA03", drv("Z9", 0, 0, seats=2, det=0), pax("B", 8, 0), pax("A", 9, 0), office=LINE_OFFICE),
        {"matched": 2, "fares": {"Z9": {"Z9": 7066, "B": 667, "A": 267}}, "total_cost_paise": 8000}),
    # pickup at driver's home (0 km leg) and passenger at the office (0 km last leg): P2 rides free
    "FA04_zero_distance_legs": (
        ds("FA04", drv("D1", 0, 0, seats=2, det=0), pax("P1", 0, 0), pax("P2", 10, 0), office=LINE_OFFICE),
        {"matched": 2, "fares": {"D1": {"D1": 4000, "P1": 4000, "P2": 0}}, "total_cost_paise": 8000}),
    "FA05_driver_alone_pays_all": (
        ds("FA05", drv("D1", 0, 0, seats=2, det=0), office=LINE_OFFICE),
        {"matched": 0, "fares": {"D1": {"D1": 8000}}, "total_cost_paise": 8000}),
    "FA06_driver_lives_at_office": (
        ds("FA06", drv("D1", 10, 0, seats=1, det=0), office=LINE_OFFICE),
        {"matched": 0, "fares": {"D1": {"D1": 0}}, "total_cost_paise": 0}),
    # 4 in the car on the last leg (800/4 = 200 each), 3 on the leg before (266 r 2)
    "FA07_full_car_four_way_split": (
        ds("FA07", drv("D1", 0, 0, seats=3, det=0), pax("P1", 7, 0), pax("P2", 8, 0), pax("P3", 9, 0),
           office=LINE_OFFICE),
        {"matched": 3, "fares": {"D1": {"D1": 6467, "P1": 867, "P2": 466, "P3": 200}}, "total_cost_paise": 8000}),
    "FA08_unmatched_pays_nothing": (
        ds("FA08", drv("D1", 0, 0, seats=1, det=0), pax("P1", 5, 0), pax("P_FAR", 5, 9), office=LINE_OFFICE),
        {"matched": 1, "must_not_match": ["P_FAR"], "fares": {"D1": {"D1": 6000, "P1": 2000}},
         "total_cost_paise": 8000}),
}


def plan(routes, unmatched=()):
    return {"routes": [{"driver_id": d, "pickup_order": list(o)} for d, o in routes.items()],
            "unmatched_passenger_ids": list(unmatched)}


# --- Change request: driver reports sick after the plan was made ---------------
# name -> (dataset, plan_before, sick_ids, expectations for the default keep_car policy)
#   rehomed       number of stranded passengers who must get a new seat
#   pickup_order  {driver_id: exact new order}
#   must_not_match ids that cannot legally be re-homed
REPLAN_FIXTURES = {
    "R01_rehome_into_free_seat": (
        ds("R01", drv("S", 0, 10, seats=1, det=0), drv("D2", 0, 10, seats=2, det=0),
           pax("P1", 3, 10), pax("P2", 7, 10)),
        plan({"S": ["P1"], "D2": ["P2"]}), ["S"],
        {"rehomed": 1, "pickup_order": {"D2": ["P1", "P2"]}}),  # insert BEFORE existing pickup
    "R02_no_free_seat": (
        ds("R02", drv("S", 0, 10, seats=1, det=0), drv("D2", 0, 10, seats=1, det=0),
           pax("P1", 3, 10), pax("P2", 7, 10)),
        plan({"S": ["P1"], "D2": ["P2"]}), ["S"],
        {"rehomed": 0, "pickup_order": {"D2": ["P2"]}}),  # (under "full", P1/P2 may swap)
    "R03_window_blocks_rehome": (
        ds("R03", drv("S", 0, 10, seats=1, at="09:00", det=0), drv("D2", 0, 10, seats=2, at="10:00", det=0),
           pax("P1", 3, 10, "08:30", "09:30")),
        plan({"S": ["P1"], "D2": []}), ["S"],
        {"rehomed": 0, "must_not_match": ["P1"]}),
    "R04_detour_blocks_rehome": (
        ds("R04", drv("S", 0, 10, seats=1, det=6), drv("D2", 0, 10, seats=2, det=0),
           pax("P1", 5, 13)),
        plan({"S": ["P1"], "D2": []}), ["S"],
        {"rehomed": 0, "must_not_match": ["P1"]}),
    "R05_detour_exactly_at_limit_after_rehome": (
        ds("R05", drv("S", 0, 10, seats=1, det=6), drv("D2", 0, 10, seats=2, det=4),
           pax("P1", 5, 12), pax("P2", 7, 10)),
        plan({"S": ["P1"], "D2": ["P2"]}), ["S"],
        {"rehomed": 1, "pickup_order": {"D2": ["P1", "P2"]}}),  # new detour 4 == limit 4
    "R06_partial_rehome": (
        ds("R06", drv("S", 0, 10, seats=2, det=0), drv("D2", 0, 10, seats=1, det=0),
           pax("P1", 3, 10), pax("P2", 6, 10)),
        plan({"S": ["P1", "P2"], "D2": []}), ["S"],
        {"rehomed": 1}),
    # Greedy trap: X can take A (0 km) or B (4 km); Y can only take A. Best: Y<-A, X<-B.
    "R07_rehome_greedy_trap": (
        ds("R07", drv("S", 0, 10, seats=2, det=4), drv("X", 0, 10, seats=1, det=4),
           drv("Y", 0, 10, seats=1, det=0), pax("A", 5, 10), pax("B", 5, 12)),
        plan({"S": ["A", "B"], "X": [], "Y": []}), ["S"],
        {"rehomed": 2, "pickup_order": {"X": ["B"], "Y": ["A"]}}),
    "R08_sick_driver_had_no_passengers": (
        ds("R08", drv("S", 0, 10, seats=2), drv("D2", 0, 10, seats=1, det=0), pax("P1", 3, 10)),
        plan({"S": [], "D2": ["P1"]}), ["S"],
        {"rehomed": 0, "pickup_order": {"D2": ["P1"]}}),
    "R09_two_drivers_sick": (
        ds("R09", drv("S1", 0, 10, seats=1, det=0), drv("S2", 0, 10, seats=1, det=0),
           drv("D3", 0, 10, seats=3, det=0), pax("P1", 2, 10), pax("P2", 4, 10), pax("P3", 6, 10)),
        plan({"S1": ["P1"], "S2": ["P3"], "D3": ["P2"]}), ["S1", "S2"],
        {"rehomed": 2, "pickup_order": {"D3": ["P1", "P2", "P3"]}}),
    "R10_only_driver_sick": (
        ds("R10", drv("S", 0, 10, seats=2, det=0), pax("P1", 3, 10), pax("P2", 6, 10)),
        plan({"S": ["P1", "P2"]}), ["S"],
        {"rehomed": 0, "must_not_match": ["P1", "P2"]}),
    # Previously unmatched passenger stays accounted for and must not jump the queue silently
    "R11_previously_unmatched_still_listed": (
        ds("R11", drv("S", 0, 10, seats=1, det=0), drv("D2", 0, 10, seats=1, det=0),
           pax("P1", 3, 10), pax("P_LEFT", 30, 30)),
        plan({"S": ["P1"], "D2": []}, unmatched=["P_LEFT"]), ["S"],
        {"rehomed": 1, "must_not_match": ["P_LEFT"], "pickup_order": {"D2": ["P1"]}}),
    # Vacant seats are only for the cancelled driver's passengers, even when a waiting passenger fits better
    "R12_vacant_seat_not_given_to_waiting_passenger": (
        ds("R12", drv("S", 0, 10, seats=1, det=4), drv("D2", 0, 10, seats=1, det=4),
           pax("P1", 5, 12), pax("P_WAIT", 5, 10)),
        plan({"S": ["P1"], "D2": []}, unmatched=["P_WAIT"]), ["S"],
        {"rehomed": 1, "must_not_match": ["P_WAIT"], "pickup_order": {"D2": ["P1"]}}),
    "R13_seat_stays_empty_if_stranded_dont_fit": (
        ds("R13", drv("S", 0, 10, seats=1, det=8), drv("D2", 0, 10, seats=1, det=0),
           pax("P1", 5, 14), pax("P_WAIT", 5, 10)),
        plan({"S": ["P1"], "D2": []}, unmatched=["P_WAIT"]), ["S"],
        {"rehomed": 0, "must_not_match": ["P1", "P_WAIT"], "pickup_order": {"D2": []}}),
    # Found by qa/fuzz_app.py (defect QA-03). Cancelling D2 strands P3. P3 fits D3 only if D3's
    # own passenger P1 is moved to D1. Decision "everyone keeps their car" => P1 stays in D3,
    # P3 unmatched. The app moves P1 (D3 -> D1) to carry one more person.
    "R14_fuzz_no_moving_people_between_cars": (
        {"name": "R14", "office": {"name": "O", "location": {"x": 6, "y": 6}}, "employees": [
            drv("D1", 5, 2, seats=2, at="09:15", det=4), drv("D2", 3, 0, seats=2, at="09:15", det=1),
            drv("D3", 4, 4, seats=1, at="09:15", det=7),
            pax("P1", 6, 5, "08:45", "09:15"), pax("P2", 5, 0, "08:30", "09:30"),
            pax("P3", 4, 1, "08:30", "09:30"), pax("P4", 0, 5, "08:30", "09:30")]},
        plan({"D1": ["P2"], "D2": ["P3"], "D3": ["P1"]}, unmatched=["P4"]), ["D2"],
        {"rehomed": 0, "must_not_match": ["P3"], "pickup_order": {"D1": ["P2"], "D3": ["P1"]}}),
}


def main_dataset_variants(main):
    """Same people, shuffled order: results must be just as good (no order dependence)."""
    shuffled = dict(main, name="Main shuffled")
    emps = list(main["employees"])
    random.Random(7).shuffle(emps)
    shuffled["employees"] = emps
    return shuffled


def large_random(n_drivers=60, n_pax=240, seed=42):
    rnd = random.Random(seed)
    times = ["08:30", "08:45", "09:00", "09:15", "09:30", "09:45", "10:00", "10:15"]
    emps = []
    for i in range(n_drivers):
        emps.append(drv(f"D{i:03}", rnd.randint(0, 30), rnd.randint(0, 30), seats=rnd.randint(0, 4),
                        at=rnd.choice(times[1:-1]), det=rnd.randint(0, 6)))
    for i in range(n_pax):
        a = rnd.randint(0, len(times) - 2)
        b = rnd.randint(a, min(a + 3, len(times) - 1))
        emps.append(pax(f"P{i:03}", rnd.randint(0, 30), rnd.randint(0, 30), times[a], times[b]))
    return {"name": "Large random", "office": {"name": "Big office", "location": {"x": 15, "y": 15}},
            "employees": emps}


def dense_neighbourhood(seed=3):
    """30 people like the brief, but living within 4 km of each other with 4-seat cars
    (defect QA-04: the app takes > 2 minutes)."""
    rnd = random.Random(seed)
    emps = [drv(f"D{i:02}", rnd.randint(0, 4), rnd.randint(0, 4), seats=4, at="09:30", det=6) for i in range(5)]
    emps += [pax(f"P{i:02}", rnd.randint(0, 4), rnd.randint(0, 4), "09:00", "10:00") for i in range(25)]
    return {"name": "Dense neighbourhood", "office": {"name": "O", "location": {"x": 9, "y": 9}},
            "employees": emps}


def write_all():
    out = os.path.join(HERE, "fixtures")
    os.makedirs(out, exist_ok=True)
    for name, (data, _) in FIXTURES.items():
        with open(os.path.join(out, f"{name}.json"), "w") as f:
            json.dump(data, f, indent=2)
    with open(os.path.join(HERE, "..", "employees.json")) as f:
        main = json.load(f)
    with open(os.path.join(out, "F21_main_shuffled.json"), "w") as f:
        json.dump(main_dataset_variants(main), f, indent=2)
    with open(os.path.join(out, "F22_large_random.json"), "w") as f:
        json.dump(large_random(), f, indent=2)
    with open(os.path.join(out, "F23_dense_neighbourhood.json"), "w") as f:
        json.dump(dense_neighbourhood(), f, indent=2)
    rdir = os.path.join(out, "replan")
    os.makedirs(rdir, exist_ok=True)
    for name, (data, before, sick, exp) in REPLAN_FIXTURES.items():
        with open(os.path.join(rdir, f"{name}.dataset.json"), "w") as f:
            json.dump(data, f, indent=2)
        with open(os.path.join(rdir, f"{name}.before.json"), "w") as f:
            json.dump(before, f, indent=2)
        with open(os.path.join(rdir, f"{name}.sick.txt"), "w") as f:
            f.write(",".join(sick) + "\n")
    print(f"wrote {len(FIXTURES) + 3} fixtures to {out} and {len(REPLAN_FIXTURES)} re-plan fixtures to {rdir}")


if __name__ == "__main__":
    write_all()

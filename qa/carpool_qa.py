"""QA library for the Great Indian Carpool: independent of the application code.

- validate(dataset, result): checks every non-negotiable constraint from CHALLENGE.md
- metrics(dataset, result): matched count, total detour, etc.
- solve_optimal(dataset): exact reference solution for the team's goal
  (1) maximise passengers matched, then (2) minimise total detour.
  Exact search; intended for small/medium datasets (the supplied one solves instantly).
"""
import itertools
import json


def load(path):
    with open(path) as f:
        return json.load(f)


def dist(a, b):
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def split_roles(dataset):
    emps = dataset["employees"]
    drivers = {e["id"]: e for e in emps if e["role"] == "driver"}
    passengers = {e["id"]: e for e in emps if e["role"] == "passenger"}
    return drivers, passengers


def route_length(office, driver, pickups):
    pts = [driver["location"]] + [p["location"] for p in pickups] + [office]
    return sum(dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def detour(office, driver, pickups):
    return route_length(office, driver, pickups) - dist(driver["location"], office)


def window_ok(driver, passenger):
    t = minutes(driver["arrival_time"])
    return minutes(passenger["arrival_earliest"]) <= t <= minutes(passenger["arrival_latest"])


def validate(dataset, result):
    """Return a list of human-readable violations. Empty list == valid."""
    errors = []
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)

    if not isinstance(result, dict):
        return ["result is not a JSON object"]
    routes = result.get("routes")
    unmatched = result.get("unmatched_passenger_ids")
    if not isinstance(routes, list):
        errors.append("'routes' missing or not a list")
        routes = []
    if not isinstance(unmatched, list):
        errors.append("'unmatched_passenger_ids' missing or not a list")
        unmatched = []

    seen_drivers = []
    assigned = {}  # passenger id -> driver id
    for r in routes:
        did = r.get("driver_id")
        order = r.get("pickup_order")
        if did not in drivers:
            errors.append(f"route driver_id {did!r} is not a driver in the dataset")
            continue
        seen_drivers.append(did)
        if not isinstance(order, list):
            errors.append(f"{did}: pickup_order missing or not a list")
            continue
        d = drivers[did]
        for pid in order:
            if pid not in passengers:
                errors.append(f"{did}: picks up {pid!r}, which is not a passenger in the dataset")
            elif pid in assigned:
                errors.append(f"{pid} assigned more than once ({assigned[pid]} and {did})")
            else:
                assigned[pid] = did
        valid_pax = [passengers[p] for p in order if p in passengers]
        if len(order) > d["passenger_seats"]:
            errors.append(f"{did}: {len(order)} passengers exceeds {d['passenger_seats']} seats")
        for p in valid_pax:
            if not window_ok(d, p):
                errors.append(
                    f"{did} arrives {d['arrival_time']}, outside {p['id']}'s window "
                    f"{p['arrival_earliest']}-{p['arrival_latest']}"
                )
        det = detour(office, d, valid_pax)
        if det > d["max_detour_km"]:
            errors.append(f"{did}: detour {det} km exceeds max {d['max_detour_km']} km (order {order})")
        # Optional extra fields: if the app reports numbers, they must be right.
        if "detour_km" in r and r["detour_km"] != det:
            errors.append(f"{did}: reported detour_km {r['detour_km']} but actual is {det}")
        for key in ("route_km", "route_distance_km", "total_distance_km", "distance_km"):
            if key in r and r[key] != route_length(office, d, valid_pax):
                errors.append(f"{did}: reported {key} {r[key]} but actual is {route_length(office, d, valid_pax)}")

    dupes = {x for x in seen_drivers if seen_drivers.count(x) > 1}
    for x in sorted(dupes):
        errors.append(f"driver {x} has more than one route")
    for x in sorted(set(drivers) - set(seen_drivers)):
        errors.append(f"driver {x} missing from routes (empty routes must still be listed)")

    unmatched_set = set()
    for pid in unmatched:
        if pid not in passengers:
            errors.append(f"unmatched id {pid!r} is not a passenger in the dataset")
        elif pid in unmatched_set:
            errors.append(f"{pid} listed twice in unmatched")
        unmatched_set.add(pid)
        if pid in assigned:
            errors.append(f"{pid} is both assigned to {assigned[pid]} and listed unmatched")
    for pid in sorted(set(passengers) - set(assigned) - unmatched_set):
        errors.append(f"passenger {pid} not accounted for (neither routed nor unmatched)")
    errors += validate_fares(dataset, result)  # only checks routes that carry fares_paise
    return errors


def metrics(dataset, result):
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    total_detour = 0
    total_km = 0
    cars_with_pax = 0
    matched = 0
    for r in result.get("routes", []):
        d = drivers.get(r.get("driver_id"))
        if not d:
            continue
        pax = [passengers[p] for p in r.get("pickup_order", []) if p in passengers]
        matched += len(pax)
        cars_with_pax += bool(pax)
        total_detour += detour(office, d, pax)
        total_km += route_length(office, d, pax)
    return {
        "passengers": len(passengers),
        "matched": matched,
        "unmatched": len(passengers) - matched,
        "match_rate_pct": round(100 * matched / len(passengers), 1) if passengers else 100.0,
        "total_detour_km": total_detour,
        "total_route_km": total_km,
        "cars_carrying_passengers": cars_with_pax,
    }


def never_matchable(dataset):
    """Passengers no driver could carry even alone (window or detour rules them out)."""
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    out = []
    for pid, p in passengers.items():
        if not any(
            d["passenger_seats"] >= 1 and window_ok(d, p) and detour(office, d, [p]) <= d["max_detour_km"]
            for d in drivers.values()
        ):
            out.append(pid)
    return sorted(out)


def _best_order(office, driver, pax):
    best = None
    for perm in itertools.permutations(pax):
        det = detour(office, driver, perm)
        if best is None or det < best[0]:
            best = (det, perm)
    return best


def solve_optimal(dataset, required=(), pinned=None):
    """Exact: max passengers matched, tie-break min total detour.
    `required`: passenger ids that must be matched (used for the keep_ride re-plan policy)."""
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    pids = sorted(passengers)
    bit = {pid: 1 << i for i, pid in enumerate(pids)}

    if pinned:  # (driver_id, passenger_id): that passenger must ride with that driver
        required = list(required) + [pinned[1]]
    options = {}
    for did, d in drivers.items():
        elig = [
            p for p in passengers.values()
            if window_ok(d, p) and detour(office, d, [p]) <= d["max_detour_km"]
            and not (pinned and p["id"] == pinned[1] and did != pinned[0])
        ]
        opts = [(0, 0, ())]
        for k in range(1, min(d["passenger_seats"], len(elig)) + 1):
            for combo in itertools.combinations(elig, k):
                det, perm = _best_order(office, d, combo)
                if det <= d["max_detour_km"]:
                    mask = sum(bit[p["id"]] for p in combo)
                    opts.append((mask, det, tuple(p["id"] for p in perm)))
        options[did] = opts

    # DP over drivers; state = set of passengers used -> best (count, -detour, plan)
    states = {0: (0, 0, ())}
    for did in sorted(drivers):
        nxt = {}
        for mask, (cnt, negdet, plan) in states.items():
            for omask, det, order in options[did]:
                if mask & omask:
                    continue
                nm = mask | omask
                val = (cnt + len(order), negdet - det, plan + ((did, order),))
                if nm not in nxt or val[:2] > nxt[nm][:2]:
                    nxt[nm] = val
        states = nxt
    req = sum(bit[p] for p in required if p in bit)
    feasible = [v for m, v in states.items() if m & req == req]
    if not feasible:
        raise ValueError("no arrangement can keep all required passengers matched")
    cnt, negdet, plan = max(feasible, key=lambda v: v[:2])
    used = {p for _, order in plan for p in order}
    return {
        "routes": [{"driver_id": did, "pickup_order": list(order)} for did, order in plan],
        "unmatched_passenger_ids": [p for p in pids if p not in used],
        "matched": cnt,
        "total_detour_km": -negdet,
    }


def solve_greedy(dataset):
    """Simple valid baseline for big datasets: each driver repeatedly adds the passenger
    whose cheapest insertion keeps the route legal with the smallest extra detour."""
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    free = set(passengers)
    routes = []
    for did in sorted(drivers):
        d = drivers[did]
        order = []
        while len(order) < d["passenger_seats"]:
            best = None
            for pid in sorted(free):
                p = passengers[pid]
                if not window_ok(d, p):
                    continue
                for i in range(len(order) + 1):
                    cand = order[:i] + [pid] + order[i:]
                    det = detour(office, d, [passengers[x] for x in cand])
                    if det <= d["max_detour_km"] and (best is None or det < best[0]):
                        best = (det, cand, pid)
            if not best:
                break
            order = best[1]
            free.discard(best[2])
        routes.append({"driver_id": did, "pickup_order": order})
    return {"routes": routes, "unmatched_passenger_ids": sorted(free)}


# ---------------------------------------------------------------------------
# Change request: a driver reports sick AFTER the arrangement was published.
# PRODUCT DECISION (22 Dec 2026): keep_car, and vacant seats go ONLY to the cancelled
# driver's passengers; previously unmatched passengers stay unmatched.
# Re-plan policies (keep_ride/full kept for comparison only):
#   keep_car  (default) passengers in healthy cars keep THAT car; pickup order may change
#             to fit newcomers in. Only the sick driver's passengers ("stranded") move.
#   keep_ride nobody who had a ride loses it, but people may switch cars.
#   full      complete re-plan on the reduced dataset; someone may lose their ride.
# In every policy: all hard rules hold, sick driver carries nobody, every passenger
# accounted for. Best = max passengers matched, then min total detour.
# ---------------------------------------------------------------------------


def without_drivers(dataset, sick_ids):
    sick = set(sick_ids)
    return dict(dataset, employees=[e for e in dataset["employees"] if e["id"] not in sick])


def _assignment(result):
    return {p: r["driver_id"] for r in result.get("routes", []) for p in r.get("pickup_order", [])}


def stranded_passengers(before, sick_ids):
    sick = set(sick_ids)
    return [p for r in before["routes"] if r["driver_id"] in sick for p in r["pickup_order"]]


def solve_replan(dataset, before, sick_ids):
    """Exact best re-plan keeping every healthy car's passengers in place."""
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    sick = set(sick_ids)
    stranded = stranded_passengers(before, sick)
    bit = {pid: 1 << i for i, pid in enumerate(stranded)}
    current = {r["driver_id"]: list(r["pickup_order"]) for r in before["routes"]}

    options = {}
    for did in sorted(d for d in drivers if d not in sick):
        d = drivers[did]
        keep = [passengers[p] for p in current.get(did, [])]
        base = detour(office, d, keep)
        free = d["passenger_seats"] - len(keep)
        elig = [passengers[p] for p in stranded if window_ok(d, passengers[p])]
        opts = [(0, base, tuple(p["id"] for p in keep))]
        for k in range(1, min(free, len(elig)) + 1):
            for combo in itertools.combinations(elig, k):
                det, perm = _best_order(office, d, list(keep) + list(combo))
                if det <= d["max_detour_km"]:
                    opts.append((sum(bit[p["id"]] for p in combo), det, tuple(p["id"] for p in perm)))
        options[did] = opts

    states = {0: (0, 0, ())}
    for did in sorted(options):
        nxt = {}
        for mask, (cnt, negdet, plan) in states.items():
            for omask, det, order in options[did]:
                if mask & omask:
                    continue
                nm = mask | omask
                val = (cnt + bin(omask).count("1"), negdet - det, plan + ((did, order),))
                if nm not in nxt or val[:2] > nxt[nm][:2]:
                    nxt[nm] = val
        states = nxt
    cnt, negdet, plan = max(states.values(), key=lambda v: v[:2])
    used = {p for _, order in plan for p in order}
    return {
        "routes": [{"driver_id": did, "pickup_order": list(order)} for did, order in plan],
        "unmatched_passenger_ids": sorted(p for p in passengers if p not in used),
        "rehomed": cnt,
        "stranded": len(stranded),
        "total_detour_km": -negdet,
    }


POLICIES = ("keep_car", "keep_ride", "full")


def best_replan(dataset, before, sick_ids, policy="keep_car"):
    """Oracle for the re-plan under a policy. Returns a result with 'matched' and 'total_detour_km'."""
    reduced = without_drivers(dataset, sick_ids)
    if policy == "keep_car":
        r = solve_replan(dataset, before, sick_ids)
        return dict(r, matched=metrics(reduced, r)["matched"])
    if policy == "keep_ride":
        sick = set(sick_ids)
        keep = [p for p, d in _assignment(before).items() if d not in sick]
        return solve_optimal(reduced, required=keep)
    if policy == "full":
        return solve_optimal(reduced)
    raise ValueError(f"unknown policy {policy!r}; use one of {POLICIES}")


def validate_replan(dataset, before, after, sick_ids, policy="keep_car"):
    """Rule check for the re-plan. Returns list of violations."""
    sick = set(sick_ids)
    drivers, _ = split_roles(dataset)
    errors = []
    for s in sick:
        if s not in drivers:
            errors.append(f"sick id {s!r} is not a driver in the dataset")
    # Customer requirement: "The cancelled driver must have no route" -> not listed in routes at all.
    kept_routes = []
    for r in after.get("routes", []):
        if r.get("driver_id") in sick:
            if r.get("pickup_order"):
                errors.append(f"cancelled driver {r['driver_id']} still has passengers {r['pickup_order']}")
            else:
                errors.append(f"cancelled driver {r['driver_id']} must have no route, but is listed (empty)")
        else:
            kept_routes.append(r)
    reduced = without_drivers(dataset, sick)
    errors += validate(reduced, dict(after, routes=kept_routes))

    # Stability promises, depending on policy.
    old, new = _assignment(before), _assignment(after)
    for pid, did in sorted(old.items()):
        if did in sick or policy == "full":
            continue
        if policy == "keep_car" and new.get(pid) != did:
            errors.append(f"{pid} had a seat with healthy driver {did} but is now {new.get(pid, 'unmatched')}")
        if policy == "keep_ride" and pid not in new:
            errors.append(f"{pid} had a ride with healthy driver {did} but is now unmatched")
    # Product decision: vacant seats go ONLY to the cancelled driver's passengers (they were
    # already notified of a ride). Anyone unmatched before stays unmatched.
    if policy != "full":
        for pid in sorted(set(before.get("unmatched_passenger_ids", [])) - set(old)):
            if pid in new:
                errors.append(f"{pid} was unmatched before the cancellation but was given a seat with "
                              f"{new[pid]}; vacant seats are only for the cancelled driver's passengers")
    return errors


def replan_metrics(dataset, before, after, sick_ids):
    sick = set(sick_ids)
    stranded = stranded_passengers(before, sick)
    new = _assignment(after)
    rehomed = [p for p in stranded if p in new]
    old_orders = {r["driver_id"]: r["pickup_order"] for r in before["routes"]}
    changed = [r["driver_id"] for r in after["routes"]
               if r["driver_id"] not in sick and r["pickup_order"] != old_orders.get(r["driver_id"], [])]
    m_before = metrics(dataset, before)
    m_after = metrics(without_drivers(dataset, sick), dict(after, routes=[r for r in after["routes"]
                                                                          if r["driver_id"] not in sick]))
    lost = sorted(p for p, d in _assignment(before).items() if d not in sick and p not in new)
    return {
        "lost_ride_although_driver_healthy": lost,
        "stranded": stranded,
        "rehomed": rehomed,
        "still_unmatched_from_sick_car": [p for p in stranded if p not in new],
        "cars_changed": changed,
        "matched_before": m_before["matched"],
        "matched_after": m_after["matched"],
        "total_detour_before_km": m_before["total_detour_km"],
        "total_detour_after_km": m_after["total_detour_km"],
    }


# ---------------------------------------------------------------------------
# Change request: fair cost sharing (₹8/km, per-leg equal split, in paise)
#   - Each leg's cost is split equally among people IN the car on that leg (driver included).
#   - Whole paise; leftover paise go one at a time in ascending employee-ID order
#     (plain string order, e.g. "D01" < "P01" < "P02").
#   - Contributions add up exactly to the route cost. Zero-distance legs cost 0.
#   - Unmatched passengers pay nothing (they appear in no fares_paise mapping).
# ---------------------------------------------------------------------------
PAISE_PER_KM = 800


def compute_fares(office, driver, pickups, paise_per_km=PAISE_PER_KM):
    """Return {employee_id: paise} for one route. `pickups` are passenger dicts in pickup order."""
    fares = {driver["id"]: 0}
    for p in pickups:
        fares[p["id"]] = 0
    stops = [driver["location"]] + [p["location"] for p in pickups] + [office]
    on_board = [driver["id"]]
    for i in range(len(stops) - 1):
        cost = dist(stops[i], stops[i + 1]) * paise_per_km
        if cost:
            share, rest = divmod(cost, len(on_board))
            for rank, eid in enumerate(sorted(on_board)):
                fares[eid] += share + (1 if rank < rest else 0)
        if i < len(pickups):
            on_board.append(pickups[i]["id"])
    return fares


def route_cost_paise(office, driver, pickups, paise_per_km=PAISE_PER_KM):
    return route_length(office, driver, pickups) * paise_per_km


def with_fares(dataset, result):
    """Copy of an export with fares_paise on every route plus total_cost_paise."""
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    out = dict(result, routes=[])
    total = 0
    for r in result["routes"]:
        d = drivers[r["driver_id"]]
        pax = [passengers[p] for p in r["pickup_order"]]
        fares = compute_fares(office, d, pax)
        total += sum(fares.values())
        out["routes"].append(dict(r, fares_paise=fares))
    out["total_cost_paise"] = total
    return out


def validate_fares(dataset, result, require=False):
    """Check fares_paise (when present, or always if require=True). Returns list of violations."""
    errors = []
    office = dataset["office"]["location"]
    drivers, passengers = split_roles(dataset)
    unmatched = set(result.get("unmatched_passenger_ids", []))
    total = 0
    for r in result.get("routes", []):
        d = drivers.get(r.get("driver_id"))
        if d is None:
            continue
        pax = [passengers[p] for p in r.get("pickup_order", []) if p in passengers]
        expected = compute_fares(office, d, pax)
        cost = route_cost_paise(office, d, pax)
        total += cost
        fares = r.get("fares_paise")
        if fares is None:
            if require:
                errors.append(f"{d['id']}: fares_paise missing")
            continue
        if not isinstance(fares, dict) or not all(isinstance(v, int) and not isinstance(v, bool)
                                                  for v in fares.values()):
            errors.append(f"{d['id']}: fares_paise must map employee id -> whole paise (int)")
            continue
        if set(fares) != set(expected):
            errors.append(f"{d['id']}: fares_paise people {sorted(fares)} != driver + passengers {sorted(expected)}")
        if sum(fares.values()) != cost:
            errors.append(f"{d['id']}: fares add up to {sum(fares.values())} paise but route costs {cost} paise")
        for eid in sorted(set(fares) & set(expected)):
            if fares[eid] != expected[eid]:
                errors.append(f"{d['id']}: {eid} pays {fares[eid]} paise, expected {expected[eid]}")
        for eid in sorted(set(fares) & unmatched):
            errors.append(f"{d['id']}: unmatched passenger {eid} is charged")
        for key in ("cost_paise", "total_cost_paise"):
            if key in r and r[key] != cost:
                errors.append(f"{d['id']}: reported {key} {r[key]} but route costs {cost}")
    if "total_cost_paise" in result and result["total_cost_paise"] != total:
        errors.append(f"total_cost_paise {result['total_cost_paise']} but routes cost {total} in total")
    return errors

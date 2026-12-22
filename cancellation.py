"""Add-on to matcher.py: update an existing plan when a driver cancels.

Normal daily matching does not use this file. It reuses the matcher's feasible
groups, goals and solver, so the hard rules are identical, and puts these goals
in front of the matcher's own:

1. Seats are protected: everyone riding with another driver still travels.
2. Most passengers carried.
3. As many people as possible stay in their current car.
4. The cancelled driver's passengers come before people who had no seat anyway.

After that the matcher's usual order applies (detour, extra travel, ...).
"""
from matcher import (MAX_DETAILED_REASONS, Group, MatchingError, _all_groups, _choose, _goals,
                     _why_unmatched, distance, driver_options, split_roles)

EQUAL = "that is equally good on every main goal, so the tie-break rules decided"


def without_drivers(data, driver_ids):
    return {**data, "employees": [e for e in data["employees"] if e["id"] not in driver_ids]}


def _cars(plan):
    """{passenger id: driver id} for everyone with a seat."""
    return {p: r["driver_id"] for r in plan["routes"] for p in r["pickup_order"]}


def _named_goals(groups, kept, displaced, history, seed, take_turns):
    """[(name, cost per group)], most important first. `kept` maps protected
    passengers to their current driver; `displaced` lost their driver."""
    core = _goals(groups, history, seed, take_turns)
    main = ["missed", "detour", "extra"] if take_turns else ["detour", "extra", "missed"]
    return [
        ("protected", [-sum(p in kept for p in g.order) for g in groups]),
        ("carried", core[0]),
        ("moved", [sum(p in kept and kept[p] != g.driver_id for p in g.order) for g in groups]),
        ("displaced", [-sum(p in displaced for p in g.order) for g in groups]),
        *zip(main, core[1:4]),
        *(("tie-break", cost) for cost in core[4:]),
    ]


def _solve(data, groups, goals, **pinned):
    drivers, passengers = split_roles(data)
    return _choose(groups, [cost for _, cost in goals], sorted(d["id"] for d in drivers),
                   sorted(p["id"] for p in passengers), **pinned)


def cancel_driver(data, plan, driver_id, history=None, seed="", take_turns=False):
    """New plan after one active driver cancels. `plan` is not modified.

    data    the day's full dataset, including drivers who have cancelled
    plan    from generate_carpools, or from an earlier cancel_driver call
    Returns the same shape as generate_carpools, plus "cancelled_driver_ids",
    "displaced_from" and "kept_cars".
    """
    if driver_id not in {r["driver_id"] for r in plan["routes"]}:
        raise MatchingError(f"{driver_id} is not an active driver in this plan.")
    history = history or {}
    cancelled = [*plan.get("cancelled_driver_ids", []), driver_id]
    active = without_drivers(data, cancelled)
    drivers, passengers = split_roles(active)
    office = data["office"]

    before = _cars(plan)
    kept = {p: d for p, d in before.items() if d != driver_id}
    # Includes people still without a seat after an earlier cancellation.
    displaced = {p: d for p, d in plan.get("displaced_from", {}).items() if p not in before}
    displaced.update({p: d for p, d in before.items() if d == driver_id})

    groups = _all_groups(active, seed)
    goals = _named_goals(groups, kept, displaced, history, seed, take_turns)
    chosen = {g.driver_id: g for g in _solve(active, groups, goals)}
    seated = {p for g in chosen.values() for p in g.order}
    if not kept.keys() <= seated:
        raise MatchingError("The current plan no longer fits the employee data, so it cannot be updated.")

    routes = []
    for d in drivers:
        direct = distance(d["location"], office)
        g = chosen.get(d["id"], Group(d["id"], (), direct, 0, 0))
        routes.append({
            "driver_id": d["id"], "driver_name": d["name"], "pickup_order": list(g.order),
            "available_seats": d["passenger_seats"], "arrival_time": d["arrival_time"],
            "route_distance_km": g.distance, "direct_distance_km": direct,
            "detour_km": g.detour, "max_detour_km": d["max_detour_km"],
        })
    unmatched = [p["id"] for p in passengers if p["id"] not in seated]
    missed = history.get("passenger_missed", {})
    result = {
        "routes": routes,
        "unmatched_passenger_ids": unmatched,
        "summary": {
            "drivers": len(drivers), "passengers": len(passengers),
            "accommodated": len(seated), "unmatched": len(unmatched),
            "total_detour_km": sum(r["detour_km"] for r in routes),
            "extra_km": sum(g.extra for g in chosen.values()),
            "missed_rides_repaid": sum(missed.get(p, 0) for p in seated),
        },
        "cancelled_driver_ids": cancelled,
        "displaced_from": displaced,
        "kept_cars": kept,
    }
    names = {e["id"]: e["name"] for e in data["employees"]}
    result["unmatched_reasons"] = {}
    for pid in unmatched:
        reason = _reason(pid, active, groups, goals, result, len(unmatched) <= MAX_DETAILED_REASONS)
        if pid in displaced:
            reason["text"] = f"Was riding with {names[displaced[pid]]}, who cancelled. {reason['text']}"
        result["unmatched_reasons"][pid] = reason
    return result


def compare_plans(before, after):
    """Who is affected, for telling people about the change."""
    old, new = _cars(before), _cars(after)
    routes = {r["driver_id"]: r for r in before["routes"]}
    return {
        "changed_car": [{"passenger_id": p, "from": old[p], "to": new[p]}
                        for p in sorted(old) if p in new and new[p] != old[p]],
        "lost_seat": [{"passenger_id": p, "from": old[p]} for p in sorted(old) if p not in new],
        "gained_seat": [{"passenger_id": p, "to": new[p]} for p in sorted(new) if p not in old],
        "new_routes": [{"driver_id": r["driver_id"],
                        "before": routes[r["driver_id"]]["pickup_order"], "after": r["pickup_order"],
                        "detour_before_km": routes[r["driver_id"]]["detour_km"],
                        "detour_after_km": r["detour_km"]}
                       for r in after["routes"]
                       if r["pickup_order"] != routes[r["driver_id"]]["pickup_order"]],
    }


# ---------------------------------------------------------- explanations

def _alternative(data, groups, goals, plan, **pinned):
    """In words: what the best updated plan with a pinned passenger would cost."""
    cars = {r["driver_id"]: frozenset(r["pickup_order"]) for r in plan["routes"]}
    alternative = {(g.driver_id, frozenset(g.order)) for g in _solve(data, groups, goals, **pinned)}
    for name, cost in goals:
        now = then = 0
        for g, c in zip(groups, cost):
            members = frozenset(g.order)
            now += c * (cars[g.driver_id] == members)
            then += c * ((g.driver_id, members) in alternative)
        if then <= now:
            continue
        if name == "protected":
            return "that would take a seat from someone who already had one"
        if name == "carried":
            return f"that would cut the number of passengers carried from {-now} to {-then}"
        if name == "moved":
            return f"that would mean {then} instead of {now} other passengers changing car"
        if name == "displaced":
            return "that would leave out someone else whose driver cancelled"
        if name == "detour":
            return f"that would raise total detour from {now} to {then} km without carrying anyone extra"
        if name == "extra":
            return (f"that would raise passengers' extra travel from {now} to {then} km in total "
                    "without carrying anyone extra")
        if name == "missed":
            return "that would leave out someone who has missed more rides on earlier days"
        break
    return EQUAL


def _reason(pid, data, groups, goals, plan, detailed):
    passenger = next(e for e in data["employees"] if e["id"] == pid)
    possible = [o["driver"] for o in driver_options(data, passenger) if o["verdict"] == "Possible"]
    if not possible:
        return _why_unmatched(pid, data, groups, plan, {}, False, detailed=False)
    why = (f"but {_alternative(data, groups, goals, plan, must_carry=pid)}." if detailed
           else "but those cars were filled in a way that scores better overall.")
    return {"code": "outcompeted", "text": f"Could ride with {', '.join(possible)}, {why}"}


def why_not_after_cancel(data, plan, driver_id, passenger_id, history=None, seed="", take_turns=False):
    """matcher.why_not for an updated plan. `data` must exclude cancelled drivers."""
    passenger = next(e for e in data["employees"] if e["id"] == passenger_id)
    option = next(o for o in driver_options(data, passenger) if o["driver_id"] == driver_id)
    if _cars(plan).get(passenger_id) == driver_id:
        return f"{passenger['name']} already rides with {option['driver']}."
    if option["verdict"] != "Possible":
        return f"Not allowed: {option['verdict'][0].lower()}{option['verdict'][1:]}."
    groups = _all_groups(data, seed)
    goals = _named_goals(groups, plan["kept_cars"], plan["displaced_from"], history or {}, seed, take_turns)
    return f"Allowed, but {_alternative(data, groups, goals, plan, must_pair=(driver_id, passenger_id))}."


def improvements_after_cancel(data, plan):
    """matcher.improvements for an updated plan: seats stay protected.
    `data` must exclude cancelled drivers."""
    found = []
    for d in split_roles(data)[0]:
        for field, step, text in (("passenger_seats", 1, "offers 1 more seat"),
                                  ("max_detour_km", 2, "accepts 2 km more detour")):
            changed = {**data, "employees": [{**e, field: e[field] + step} if e["id"] == d["id"] else e
                                             for e in data["employees"]]}
            groups = _all_groups(changed, "")
            goals = _named_goals(groups, plan["kept_cars"], plan["displaced_from"], {}, "", False)
            chosen = _solve(changed, groups, goals[:5])  # down to total detour
            count = sum(len(g.order) for g in chosen)
            if count > plan["summary"]["accommodated"]:
                found.append({"change": f"{d['name']} {text}", "carried": count,
                              "total_detour_km": sum(g.detour for g in chosen)})
    return sorted(found, key=lambda f: (-f["carried"], f["total_detour_km"], f["change"]))

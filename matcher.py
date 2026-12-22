"""Carpool matching engine. No UI code, so it can be tested or put behind an API.

How it works
------------
1. For every driver, list every group of passengers that satisfies ALL hard
   constraints (seats, inclusive arrival window, maximum detour), together with
   the shortest pickup route for that group.
2. Pick at most one group per driver, with each passenger in at most one group,
   by integer programming. Goals are applied strictly in order: a later goal
   only ever chooses between arrangements that tie on every earlier goal.

This is exact, not a heuristic: no arrangement with more passengers exists, nor
one that ties on passengers and does better on the next goal, and so on down.
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_array, lil_array

# Safety stop for unusually large inputs, so the app reports a clear error
# instead of running out of memory.
MAX_GROUPS = 200_000
# Each detailed "why unmatched" needs its own optimisation run, so past this many
# unmatched passengers a short reason is given instead.
MAX_DETAILED_REASONS = 10


class MatchingError(Exception):
    pass


@dataclass(frozen=True)
class Group:
    """One feasible car: a driver, a set of passengers and their best route."""
    driver_id: str
    order: tuple       # passenger ids in pickup order
    distance: int
    detour: int
    ride: int          # sum of in-car km over the passengers
    extra: int = 0     # of which: more than going straight to the office


# ---------------------------------------------------------------- basics

def distance(a, b):
    """Manhattan distance in grid kilometres."""
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def minutes(value):
    t = datetime.strptime(value, "%H:%M")
    return t.hour * 60 + t.minute


def arrival_ok(driver, passenger):
    """Fixed driver arrival lies in the passenger's window, both ends included."""
    return (minutes(passenger["arrival_earliest"])
            <= minutes(driver["arrival_time"])
            <= minutes(passenger["arrival_latest"]))


def neutral_number(seed, *parts):
    """Repeatable pseudo-random number: same date gives the same answer, but no
    employee is favoured by their ID or their position in the file."""
    text = "|".join([str(seed), *map(str, parts)])
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) % 100_000 + 1


def split_roles(data):
    drivers = [e for e in data["employees"] if e["role"] == "driver"]
    passengers = [e for e in data["employees"] if e["role"] == "passenger"]
    return drivers, passengers


# ---------------------------------------------------- step 1: feasible groups

def feasible_groups(driver, passengers, office, seed=""):
    """Every non-empty passenger group this driver can legally carry.

    Groups grow one passenger at a time. Adding a stop never shortens a
    Manhattan route, so once a group breaks the detour limit no larger group
    containing it can work, and it is dropped.

    A route is scored as (length, total in-car km, neutral number), compared in
    that order. So the shortest route always wins; between equally short routes,
    the one where passengers spend less distance in the car wins.
    """
    direct = distance(driver["location"], office)
    limit = direct + driver["max_detour_km"]
    people = sorted((p for p in passengers if arrival_ok(driver, p)), key=lambda p: p["id"])
    by_id = {p["id"]: p for p in people}
    did = driver["id"]

    # level[group][last] = (score so far, pickup order), route ending at `last`
    level = {}
    for p in people:
        first = distance(driver["location"], p["location"])
        level[frozenset([p["id"]])] = {
            p["id"]: ((first, 0, neutral_number(seed, did, "", p["id"])), (p["id"],))}

    groups = []
    size = 1
    while level and size <= driver["passenger_seats"]:
        kept = {}
        for members, ends in level.items():
            finished = []
            for last, ((length, ride, tie), order) in ends.items():
                leg = distance(by_id[last]["location"], office)
                finished.append((length + leg, ride + size * leg, tie, order))
            total, ride, _, order = min(finished)
            if total <= limit:
                kept[members] = ends
                alone = sum(distance(by_id[p]["location"], office) for p in members)
                groups.append(Group(did, order, total, total - direct, ride, ride - alone))
                if len(groups) > MAX_GROUPS:
                    raise MatchingError(
                        "Too many possible passenger groups for driver "
                        f"{driver['name']}. Reduce seats or the detour limit, or split the dataset.")
        size += 1
        if size > driver["passenger_seats"]:
            break

        level = {}
        for bigger in {m | {pid} for m in kept for pid in by_id if pid not in m}:
            smaller = {pid: bigger - {pid} for pid in bigger}
            if any(s not in kept for s in smaller.values()):
                continue
            ends = {}
            for last, rest in smaller.items():
                options = []
                for prev, ((length, ride, tie), order) in kept[rest].items():
                    leg = distance(by_id[prev]["location"], by_id[last]["location"])
                    options.append(((length + leg, ride + (size - 1) * leg,
                                     tie + neutral_number(seed, did, prev, last)),
                                    order + (last,)))
                ends[last] = min(options)
            level[bigger] = ends
    return groups


# ------------------------------------------------ step 2: choose the groups

def _choose(groups, goals, driver_ids, passenger_ids, must_carry=None, must_pair=None):
    """Minimise `goals` one after another, each without worsening the ones before.

    Returns None if the pinned passenger or pair cannot be satisfied.
    """
    if must_pair:
        # Only groups of the pinned driver may contain the pinned passenger.
        d, p = must_pair
        keep = [i for i, g in enumerate(groups) if p not in g.order or g.driver_id == d]
        groups = [groups[i] for i in keep]
        goals = [[c[i] for i in keep] for c in goals]
        must_carry = p
    if not groups:
        return None if must_carry else []

    row = {("d", x): i for i, x in enumerate(driver_ids)}
    row.update({("p", x): i + len(driver_ids) for i, x in enumerate(passenger_ids)})
    uses = lil_array((len(row), len(groups)))
    for j, g in enumerate(groups):
        uses[row[("d", g.driver_id)], j] = 1
        for pid in g.order:
            uses[row[("p", pid)], j] = 1
    lower = np.zeros(len(row))
    if must_carry:
        lower[row[("p", must_carry)]] = 1
    constraints = [LinearConstraint(csr_array(uses), lower, np.ones(len(row)))]

    chosen = []
    for cost in goals:
        cost = np.asarray(cost, dtype=float)
        if not cost.any():
            continue
        result = milp(cost, integrality=np.ones(len(groups)), bounds=Bounds(0, 1),
                      constraints=constraints, options={"mip_rel_gap": 0})
        if result.status == 2:
            return None
        if result.x is None or result.status != 0:
            raise MatchingError(f"The optimiser stopped early: {result.message}")
        chosen = [j for j, v in enumerate(result.x) if v > 0.5]
        best = cost[chosen].sum()
        # All costs are whole numbers, so +0.5 only absorbs rounding error.
        constraints.append(LinearConstraint(csr_array(cost.reshape(1, -1)), -np.inf, best + 0.5))
    return [groups[j] for j in chosen]


def _all_groups(data, seed):
    drivers, passengers = split_roles(data)
    drivers = sorted(drivers, key=lambda d: d["id"])
    return [g for d in drivers for g in feasible_groups(d, passengers, data["office"], seed)]


def _main_goals(groups, history, take_turns):
    """The goals that decide who travels, most important first."""
    missed = history.get("passenger_missed", {})
    most_passengers = [-len(g.order) for g in groups]
    left_out_before = [-sum(missed.get(p, 0) for p in g.order) for g in groups]
    total_detour = [g.detour for g in groups]
    extra_km = [g.extra for g in groups]
    if take_turns:
        return [most_passengers, left_out_before, total_detour, extra_km]
    return [most_passengers, total_detour, extra_km, left_out_before]


def _goals(groups, history, seed, take_turns):
    past_km = history.get("driver_detour_km", {})
    past_riders = history.get("driver_passengers", {})

    def growth(before, added):
        # Increase in the square of a running total. Minimising the sum of
        # squares pushes load towards whoever has carried least so far.
        return (before + added) ** 2 - before ** 2

    return _main_goals(groups, history, take_turns) + [
        # balance detour km between drivers, including earlier days
        [growth(past_km.get(g.driver_id, 0), g.detour) for g in groups],
        # share passengers between drivers, including earlier days
        [growth(past_riders.get(g.driver_id, 0), len(g.order)) for g in groups],
        # neutral tie-break
        [neutral_number(seed, g.driver_id, *sorted(g.order)) for g in groups],
    ]


def generate_carpools(data, history=None, seed="", take_turns=False):
    """Best arrangement for a normalised, validated dataset.

    history     running totals from earlier days (see history.py)
    seed        normally the travel date; drives the neutral tie-break
    take_turns  False: the best overall experience wins (least detour for
                drivers, then least extra travel for passengers), and earlier
                missed rides only break ties. True: passengers left out on
                earlier days come before detour. Neither ever reduces the
                number of passengers carried.
    """
    drivers, passengers = split_roles(data)
    office = data["office"]
    history = history or {}
    groups = _all_groups(data, seed)
    driver_ids = sorted(d["id"] for d in drivers)
    passenger_ids = sorted(p["id"] for p in passengers)
    chosen = {g.driver_id: g for g in _choose(
        groups, _goals(groups, history, seed, take_turns), driver_ids, passenger_ids)}

    routes = []
    for d in drivers:
        direct = distance(d["location"], office)
        g = chosen.get(d["id"], Group(d["id"], (), direct, 0, 0))
        routes.append({
            "driver_id": d["id"], "driver_name": d["name"],
            "pickup_order": list(g.order),
            "available_seats": d["passenger_seats"], "arrival_time": d["arrival_time"],
            "route_distance_km": g.distance, "direct_distance_km": direct,
            "detour_km": g.detour, "max_detour_km": d["max_detour_km"],
        })
    seated = {pid for r in routes for pid in r["pickup_order"]}
    unmatched = [p["id"] for p in passengers if p["id"] not in seated]
    result = {
        "routes": routes,
        "unmatched_passenger_ids": unmatched,
        "summary": {
            "drivers": len(drivers), "passengers": len(passengers),
            "accommodated": len(seated), "unmatched": len(unmatched),
            "total_detour_km": sum(r["detour_km"] for r in routes),
            # how much further passengers travel than going straight to the office
            "extra_km": sum(g.extra for g in chosen.values()),
            # past missed rides of everyone who has a seat this time
            "missed_rides_repaid": sum(history.get("passenger_missed", {}).get(p, 0) for p in seated),
        },
    }
    result["unmatched_reasons"] = {
        pid: _why_unmatched(pid, data, groups, result, history, take_turns,
                            detailed=len(unmatched) <= MAX_DETAILED_REASONS)
        for pid in unmatched}
    return result


# ---------------------------------------------------------- explanations

def driver_options(data, passenger):
    """How each driver looks for one passenger, ignoring everyone else."""
    rows = []
    for d in split_roles(data)[0]:
        alone = (distance(d["location"], passenger["location"])
                 + distance(passenger["location"], data["office"])
                 - distance(d["location"], data["office"]))
        on_time = arrival_ok(d, passenger)
        if not on_time:
            verdict = "Arrives outside the passenger's window"
        elif d["passenger_seats"] < 1:
            verdict = "No passenger seats"
        elif alone > d["max_detour_km"]:
            verdict = f"Detour too long ({alone} km, limit {d['max_detour_km']} km)"
        else:
            verdict = "Possible"
        rows.append({"driver_id": d["id"], "driver": d["name"], "arrives": d["arrival_time"],
                     "detour_alone_km": alone, "limit_km": d["max_detour_km"], "verdict": verdict})
    return rows


def _alternative(data, groups, summary, history, take_turns, **pinned):
    """In words: what the best arrangement with a pinned passenger would cost."""
    drivers, passengers = split_roles(data)
    alternative = _choose(groups, _main_goals(groups, history, take_turns),
                          sorted(d["id"] for d in drivers), sorted(p["id"] for p in passengers), **pinned)
    count = sum(len(g.order) for g in alternative)
    km = sum(g.detour for g in alternative)
    missed = history.get("passenger_missed", {})
    extra = sum(g.extra for g in alternative)
    owed = sum(missed.get(p, 0) for g in alternative for p in g.order)

    fewer = f"that would cut the number of passengers carried from {summary['accommodated']} to {count}"
    unfair = "that would leave out someone who has missed more rides on earlier days"
    longer = (f"that would raise total detour from {summary['total_detour_km']} to {km} km "
              "without carrying anyone extra")
    slower = (f"that would raise passengers' extra travel from {summary['extra_km']} to {extra} km in total "
              "without carrying anyone extra")
    fairness = [(owed < summary["missed_rides_repaid"], unfair)]
    comfort = [(km > summary["total_detour_km"], longer), (extra > summary["extra_km"], slower)]
    checks = fairness + comfort if take_turns else comfort + fairness
    for worse, text in [(count < summary["accommodated"], fewer)] + checks:
        if worse:
            return text
    return "that is equally good on every main goal, so the tie-break rules decided"


def _why_unmatched(pid, data, groups, result, history, take_turns, detailed):
    passenger = next(p for p in data["employees"] if p["id"] == pid)
    options = driver_options(data, passenger)
    possible = [o for o in options if o["verdict"] == "Possible"]
    if possible:
        names = ", ".join(o["driver"] for o in possible)
        if not detailed:
            return {"code": "outcompeted", "text": f"Could ride with {names}, but those cars "
                    "were filled in a way that scores better overall."}
        return {"code": "outcompeted", "text": f"Could ride with {names}, but "
                + _alternative(data, groups, result["summary"], history, take_turns, must_carry=pid) + "."}
    in_window = [o for o in options if not o["verdict"].startswith("Arrives")]
    window = f"{passenger['arrival_earliest']}–{passenger['arrival_latest']}"
    if not in_window:
        return {"code": "no_driver_in_window",
                "text": f"No driver arrives at the office between {window}."}
    detail = "; ".join(f"{o['driver']}: {o['verdict'][0].lower()}{o['verdict'][1:]}" for o in in_window)
    return {"code": "no_reachable_driver",
            "text": f"No driver arriving in {window} can take this passenger. {detail}."}


def why_not(data, result, driver_id, passenger_id, history=None, seed="", take_turns=False):
    """What would happen if this passenger had to ride with this driver?"""
    passenger = next(p for p in data["employees"] if p["id"] == passenger_id)
    option = next(o for o in driver_options(data, passenger) if o["driver_id"] == driver_id)
    route = next(r for r in result["routes"] if r["driver_id"] == driver_id)
    if passenger_id in route["pickup_order"]:
        return f"{passenger['name']} already rides with {option['driver']}."
    if option["verdict"] != "Possible":
        return f"Not allowed: {option['verdict'][0].lower()}{option['verdict'][1:]}."
    text = _alternative(data, _all_groups(data, seed), result["summary"], history or {}, take_turns,
                        must_pair=(driver_id, passenger_id))
    return f"Allowed, but {text}."


def improvements(data, summary):
    """Single changes to one driver that would let more passengers travel."""
    found = []
    for d in split_roles(data)[0]:
        for field, step, text in (("passenger_seats", 1, "offers 1 more seat"),
                                  ("max_detour_km", 2, "accepts 2 km more detour")):
            changed = {**data, "employees": [{**e, field: e[field] + step} if e["id"] == d["id"] else e
                                             for e in data["employees"]]}
            groups = _all_groups(changed, "")
            drivers, passengers = split_roles(changed)
            chosen = _choose(groups, _main_goals(groups, {}, False)[:2], sorted(x["id"] for x in drivers),
                             sorted(x["id"] for x in passengers))
            count = sum(len(g.order) for g in chosen)
            if count > summary["accommodated"]:
                found.append({"change": f"{d['name']} {text}", "carried": count,
                              "total_detour_km": sum(g.detour for g in chosen)})
    return sorted(found, key=lambda f: (-f["carried"], f["total_detour_km"], f["change"]))

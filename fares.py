"""Add-on to matcher.py: shares each car's running cost among the people in it.

All amounts are whole paise, so contributions always add up exactly.
"""
from matcher import distance

PAISE_PER_KM = 800  # ₹8


def split_evenly(amount, ids):
    """{id: paise}. Leftover paise go one each to the lowest employee IDs (text order)."""
    share, left = divmod(amount, len(ids))
    return {pid: share + (n < left) for n, pid in enumerate(sorted(ids))}


def route_legs(data, route):
    """Each leg with its cost and who pays what. A passenger is in the car, and
    paying, only from the leg that starts at their own pickup."""
    places = {e["id"]: e["location"] for e in data["employees"]}
    stops = [route["driver_id"], *route["pickup_order"]]
    ends = [*stops[1:], None]  # None is the office
    legs = []
    for n, (start, end) in enumerate(zip(stops, ends), 1):
        km = distance(places[start], data["office"] if end is None else places[end])
        legs.append({"from": start, "to": end, "km": km, "cost_paise": km * PAISE_PER_KM,
                     "shares_paise": split_evenly(km * PAISE_PER_KM, stops[:n])})
    return legs


def route_fares(data, route):
    """{employee id: paise} for everyone in this car, driver first, in pickup order."""
    fares = dict.fromkeys([route["driver_id"], *route["pickup_order"]], 0)
    for leg in route_legs(data, route):
        for pid, paise in leg["shares_paise"].items():
            fares[pid] += paise
    return fares


def rupees(paise):
    return f"₹{paise // 100:,}.{paise % 100:02d}"

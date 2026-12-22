from fractions import Fraction

import pytest

from cancellation import cancel_driver, without_drivers
from fares import route_fares, route_legs, rupees, split_evenly
from matcher import generate_carpools
from test_matcher import driver, pune, rider, world


def car(d, *order):
    return {"driver_id": d, "pickup_order": list(order)}


def test_example_from_the_brief():
    data = {"office": {"x": 10, "y": 0}, "employees": [driver("D1", 0, 0), rider("P1", 5, 0)]}
    assert route_fares(data, car("D1", "P1")) == {"D1": 6000, "P1": 2000}


def test_driver_alone_pays_everything():
    assert route_fares(world(driver("D1", 4, 10)), car("D1")) == {"D1": 4800}


def test_leftover_paise_go_to_the_lowest_ids():
    assert split_evenly(800, ["C", "A", "B"]) == {"A": 267, "B": 267, "C": 266}
    assert split_evenly(801, ["B", "A"]) == {"A": 401, "B": 400}
    assert split_evenly(0, ["A", "B"]) == {"A": 0, "B": 0}


def test_leftover_paise_ignore_role_and_pickup_order():
    # The driver has the highest ID and B is picked up before A.
    data = world(driver("Z", 9, 10), rider("B", 9, 10), rider("A", 9, 10))
    assert route_fares(data, car("Z", "B", "A")) == {"Z": 266, "B": 267, "A": 267}


def test_leftover_paise_are_given_out_leg_by_leg():
    # Two separate 1 km legs shared by three, then by four: 267+267+266, then 200 each.
    data = world(driver("D", 8, 10), rider("P1", 8, 10), rider("P2", 8, 10), rider("P3", 9, 10))
    assert route_fares(data, car("D", "P1", "P2", "P3")) == {"D": 467, "P1": 467, "P2": 466, "P3": 200}


def test_zero_distance_legs_cost_nothing():
    data = world(driver("D1", 10, 10), rider("P1", 10, 10))
    assert [leg["cost_paise"] for leg in route_legs(data, car("D1", "P1"))] == [0, 0]
    assert route_fares(data, car("D1", "P1")) == {"D1": 0, "P1": 0}


def check_plan(data, plan):
    for r in plan["routes"]:
        fares = route_fares(data, r)
        assert sum(fares.values()) == r["route_distance_km"] * 800
        assert list(fares) == [r["driver_id"], *r["pickup_order"]]
        assert all(type(v) is int and v >= 0 for v in fares.values())
        legs = route_legs(data, r)
        for pid, paid in fares.items():
            aboard = [leg for leg in legs if pid in leg["shares_paise"]]
            exact = sum(Fraction(leg["cost_paise"], len(leg["shares_paise"])) for leg in aboard)
            assert abs(paid - exact) < max(len(aboard), 1)  # under 1 paisa per leg
    return sum(sum(route_fares(data, r).values()) for r in plan["routes"])


@pytest.mark.parametrize("day", ["2026-12-22", "2026-12-23", "2026-12-24"])
def test_pune_adds_up_exactly(day):
    # Direct routes total 74 km, plus the 8 km detour: 82 km at ₹8.
    assert check_plan(pune(), generate_carpools(pune(), seed=day)) == 82 * 800


def test_after_a_cancellation_the_driver_and_their_passengers_pay_nothing():
    plan = cancel_driver(pune(), generate_carpools(pune(), seed="s"), "D02", seed="s")
    data = without_drivers(pune(), ["D02"])
    check_plan(data, plan)
    paying = {p for r in plan["routes"] for p in route_fares(data, r)}
    assert not paying & {"D02", "P03", "P04", "P05"}


def test_rupees():
    assert [rupees(p) for p in (0, 5, 6000, 123456)] == ["₹0.00", "₹0.05", "₹60.00", "₹1,234.56"]

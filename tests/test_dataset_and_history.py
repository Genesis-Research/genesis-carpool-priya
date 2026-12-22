import copy
import json
from pathlib import Path

import pytest

from dataset import normalize_dataset, validate_dataset
from history import History
from matcher import generate_carpools

ROOT = Path(__file__).parent.parent
GOOD = normalize_dataset(json.loads((ROOT / "employees.json").read_text()))


@pytest.mark.parametrize("name", ["employees.json", "sample_employees.json"])
def test_supplied_files_are_valid(name):
    assert validate_dataset(normalize_dataset(json.loads((ROOT / name).read_text()))) == []


@pytest.mark.parametrize("bad", [None, [], "x", 3, {}, {"office": 1, "employees": 2},
                                 {"office": {"location": 4}, "employees": [1, None, {}]}])
def test_malformed_files_give_messages_not_crashes(bad):
    assert validate_dataset(normalize_dataset(bad))


@pytest.mark.parametrize("index,field,value", [
    (0, "passenger_seats", -1), (0, "passenger_seats", 1.5), (0, "passenger_seats", True),
    (0, "max_detour_km", "4"), (0, "arrival_time", "9:30"), (0, "arrival_time", "24:00"),
    (0, "arrival_time", None), (0, "id", "D02"), (0, "id", ["D01"]), (0, "name", " "),
    (0, "location", {"x": 1}), (0, "location", {"x": -1, "y": 2}), (0, "role", "pilot"),
    (8, "arrival_latest", "08:00"), (8, "arrival_earliest", "09:75")])
def test_bad_fields_are_reported(index, field, value):
    data = copy.deepcopy(GOOD)
    data["employees"][index][field] = value
    assert len(validate_dataset(data)) == 1


def test_history_round_trip(tmp_path):
    h = History(tmp_path / "history.json")
    result = generate_carpools(GOOD, seed="a")
    h.confirm("2026-12-21", GOOD, result)
    h.confirm("2026-12-21", GOOD, result)  # same day twice counts once
    assert h.totals(GOOD, "2026-12-21")["days"] == 0  # a day never counts against itself
    past = h.totals(GOOD, "2026-12-22")
    assert past["days"] == 1
    assert sum(past["driver_detour_km"].values()) == 8
    assert past["passenger_missed"]["P12"] == 1
    renamed = copy.deepcopy(GOOD)
    renamed["employees"][19]["name"] = "Someone else"
    assert "P12" not in h.totals(renamed, "2026-12-22")["passenger_missed"]


def test_damaged_history_is_reported(tmp_path):
    path = tmp_path / "history.json"
    path.write_text("{oops")
    with pytest.raises(ValueError):
        History(path).days()


def test_left_out_passenger_rotates_in_over_time(tmp_path):
    def simulate(take_turns):
        h = History(tmp_path / f"{take_turns}.json")
        for n in range(1, 11):
            day = f"2027-01-{n:02d}"
            result = generate_carpools(GOOD, h.totals(GOOD, day), day, take_turns)
            assert result["summary"]["accommodated"] == 18
            h.confirm(day, GOOD, result)
        return h.totals(GOOD, "2027-02-01")["passenger_missed"]
    assert simulate(False)["P12"] == 10
    fair = simulate(True)
    # P17 and P21 have no driver who may legally take them. Everyone else takes turns.
    assert max(n for p, n in fair.items() if p not in ("P17", "P21")) <= 3

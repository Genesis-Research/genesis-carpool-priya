"""Runs the real Streamlit script without a browser."""
import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app(tmp_path):
    # Work on a copy so tests never touch the real history.json.
    for name in ("app.py", "matcher.py", "cancellation.py", "fares.py", "dataset.py", "history.py", "employees.json", "sample_employees.json"):
        shutil.copy(ROOT / name, tmp_path)
    at = AppTest.from_file(str(tmp_path / "app.py"), default_timeout=60).run()
    at.folder = tmp_path
    return at


def ok(at):
    assert not at.exception, at.exception
    return at


def test_first_screen(app):
    ok(app)
    assert app.metric[0].value == "18 of 22"
    assert app.metric[1].value == "8 km"


def test_suggestions(app):
    ok(app.toggle[0].set_value(True).run())


def test_every_passenger_can_be_explained(app):
    box = next(s for s in app.selectbox if s.label == "Passenger")
    for pid in ("P01", "P12", "P21"):
        ok(box.set_value(pid).run())


def test_confirm_then_next_day_uses_history(app):
    next(b for b in app.button if b.label.startswith("Confirm")).click().run()
    ok(app)
    assert (app.folder / "history.json").exists()
    import datetime
    app.date_input[0].set_value(app.date_input[0].value + datetime.timedelta(days=1)).run()
    ok(app)
    assert any("1 confirmed day" in m.value for m in app.markdown)


def test_absences_and_other_sources(app):
    drivers = [f"D0{i}" for i in range(1, 9)]
    ok(app.multiselect[0].set_value(drivers).run())
    assert app.metric[0].value == "0 of 22"
    ok(app.multiselect[0].set_value([f"P{i:02d}" for i in range(1, 23)]).run())
    assert app.metric[0].value == "0 of 0"
    ok(app.sidebar.radio[0].set_value("Small sample").run())
    ok(app.sidebar.radio[0].set_value("Upload a file").run())


def test_damaged_history_does_not_break_the_app(app):
    (app.folder / "history.json").write_text("{oops")
    ok(app.run())
    assert app.warning


def pick_cancelled(app, driver_id):
    return ok(next(s for s in app.selectbox if s.key == "cancel_pick").set_value(driver_id).run())


def press(app, start):
    return ok(next(b for b in app.button if b.label.startswith(start)).click().run())


def text(app):
    return "\n".join(m.value for m in app.markdown)


def saved(app):
    return next(iter(json.loads((app.folder / "history.json").read_text()).values()))


def test_cancel_is_previewed_then_applied_then_undone(app):
    pick_cancelled(app, "D02")
    assert "18 → 15" in text(app) and "Ananya (P04), was with Meera" in text(app)
    assert app.metric[0].value == "18 of 22"  # not applied yet

    press(app, "Approve plan without Meera")
    assert app.metric[0].value == "15 of 22"
    assert app.metric[3].value == "7 of 7"
    assert ":red[**Cancelled**]" in text(app)
    assert "Was riding with Meera, who cancelled." in text(app)
    assert not (app.folder / "history.json").exists()  # the day was never confirmed
    ok(next(s for s in app.selectbox if s.label == "Passenger").set_value("P03").run())
    ok(app.toggle[0].set_value(True).run())

    pick_cancelled(app, "D08")
    press(app, "Approve plan without Kavya")
    assert app.metric[3].value == "6 of 6"
    press(app, "Undo all cancellations")
    assert app.metric[0].value == "18 of 22"


def test_cancel_updates_a_day_that_was_already_confirmed(app):
    press(app, "Confirm")
    assert "D02:Meera" in saved(app)["drivers"]
    pick_cancelled(app, "D02")
    assert "D02:Meera" in saved(app)["drivers"]  # a preview saves nothing
    press(app, "Approve plan without Meera")
    assert "D02:Meera" not in saved(app)["drivers"]
    assert "P04:Ananya" in saved(app)["unmatched"]
    press(app, "Undo all cancellations")
    assert "D02:Meera" in saved(app)["drivers"]


def test_cancel_leaves_a_day_saved_with_other_inputs_alone(app):
    press(app, "Confirm")
    before = saved(app)
    ok(app.multiselect[0].set_value(["D01"]).run())
    pick_cancelled(app, "D02")
    press(app, "Approve plan without Meera")
    assert saved(app) == before
    assert "different inputs" in app.success[0].value


def test_changing_inputs_after_a_cancellation_warns(app):
    pick_cancelled(app, "D02")
    press(app, "Approve plan without Meera")
    ok(app.multiselect[0].set_value(["P01"]).run())
    assert "not applied here" in app.warning[0].value
    ok(app.multiselect[0].set_value([]).run())
    assert app.metric[0].value == "15 of 22"


def test_costs_are_shown_for_everyone(app):
    assert app.metric[4].value == "₹656.00"  # 82 km at ₹8
    table = next(d.value for d in app.dataframe if "Pays" in d.value)
    assert len(table) == 30
    paise = lambda t: sum(round(float(v.strip("₹").replace(",", "")) * 100) for v in t["Pays"])
    assert paise(table) == 65600
    assert set(table[table["Car"] == "Unmatched"]["Pays"]) == {"₹0.00"}

    pick_cancelled(app, "D02")
    press(app, "Approve plan without Meera")
    table = next(d.value for d in app.dataframe if "Pays" in d.value)
    assert len(table) == 30
    assert table[table["Person"] == "Meera (D02)"]["Pays"].tolist() == ["₹0.00"]
    assert paise(table) == 53600  # Meera's 15 km route is gone


def test_no_drivers_means_no_costs(app):
    ok(app.multiselect[0].set_value([f"D0{i}" for i in range(1, 9)]).run())
    assert app.metric[4].value == "₹0.00"

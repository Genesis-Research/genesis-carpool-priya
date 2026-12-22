"""Runs the real Streamlit script without a browser."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app(tmp_path):
    # Work on a copy so tests never touch the real history.json.
    for name in ("app.py", "matcher.py", "dataset.py", "history.py", "employees.json", "sample_employees.json"):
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

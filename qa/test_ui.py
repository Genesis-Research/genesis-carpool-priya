"""UI regression tests for the Streamlit app (driven headlessly, no browser).
Skipped when streamlit is not installed or app.py is not next to this folder.
Run: python3 -m unittest qa.test_ui -v   (from the app repo, with requirements.txt installed)
"""
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ("app.py", "matcher.py", "cancellation.py", "fares.py", "dataset.py", "history.py",
         "employees.json", "sample_employees.json")

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None


@unittest.skipUnless(AppTest and os.path.exists(os.path.join(ROOT, "app.py")), "needs streamlit and app.py")
class CancelledDriverStaysCancelled(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()  # copy, so history.json is never touched
        for name in FILES:
            shutil.copy(os.path.join(ROOT, name), self.tmp)
        self.at = AppTest.from_file(os.path.join(self.tmp, "app.py"), default_timeout=120).run()
        box = next(s for s in self.at.selectbox if s.key == "cancel_pick")
        box.set_value("D02").run()
        next(b for b in self.at.button if b.label.startswith("Approve")).click().run()
        self.assertEqual(self.at.metric[0].value, "15 of 22")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def assert_d02_cancelled(self, after):
        self.assertFalse(self.at.exception)
        cancelled = [m.value for m in self.at.markdown if "Cancelled" in m.value]
        self.assertTrue(cancelled, f"after {after}: D02 (Meera) is driving again although she cancelled "
                                   f"(QA-02). Screen shows {self.at.metric[0].value} passengers on time.")

    def test_marking_another_person_absent_keeps_cancellation(self):
        self.at.multiselect[0].set_value(["P12"]).run()  # P12 had no seat anyway
        self.assert_d02_cancelled("marking P12 as not travelling")

    def test_switching_fairness_mode_keeps_cancellation(self):
        self.at.radio[1].set_value(True).run()
        self.assert_d02_cancelled("switching to 'take turns'")

    def test_organiser_is_not_told_people_may_change_car(self):
        """Product decision: everyone keeps their car (QA-03)."""
        box = next(s for s in self.at.selectbox if s.key == "cancel_pick")
        box.set_value("D08").run()
        captions = " ".join(c.value for c in self.at.caption)
        self.assertNotIn("may change car", captions)


if __name__ == "__main__":
    unittest.main()

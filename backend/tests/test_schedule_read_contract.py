"""Run from backend: python -m unittest discover -s tests -p 'test_schedule_read_contract.py'."""
import os
import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

# Importing the application constructs the engine but does not connect.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET", "test-only-not-for-deployment")

from app.planner import schedule_task_details, snapshot


def work(**changes):
    values = dict(id="w1", code="01", title="Work", section="Track",
                  start_date=date(2026, 1, 1), end_date=date(2026, 1, 5),
                  version=1, linear=True, axis_id="a1", start_m=0,
                  end_m=200, unit="m", planned=Decimal("125.500"),
                  status="in_progress", actual_start=date(2026, 1, 2),
                  actual_end=None)
    return SimpleNamespace(**(values | changes))


class ScheduleReadContractTest(unittest.TestCase):
    def test_persisted_volume(self):
        result = schedule_task_details(work(), Decimal("62.750"))
        self.assertEqual(result["volume"], 125.5)
        self.assertEqual(result["actual_volume"], 62.75)
        self.assertEqual(result["progress_pct"], 50)
        self.assertEqual(result["pk_start"], 0)
        self.assertEqual(result["pk_end"], 200)
        self.assertEqual(result["actual_start"], "2026-01-02")
        self.assertIsNone(result["actual_end"])

    def test_non_linear_work_does_not_invent_chainage(self):
        result = schedule_task_details(work(linear=False), 0)
        self.assertIsNone(result["pk_start"])
        self.assertIsNone(result["pk_end"])
        self.assertEqual(result["progress_pct"], 0)

    def test_zero_planned_volume_is_undefined_progress(self):
        self.assertIsNone(schedule_task_details(work(planned=0), 0)["progress_pct"])

    @patch("app.planner.membership")
    def test_recorder_snapshot_remains_v1(self, membership):
        membership.return_value = SimpleNamespace(roles=["Planner"])
        db = MagicMock()
        db.scalars.side_effect = [[work()], []]
        result = snapshot(db, "p1", object())
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(set(result["tasks"][0]), {
            "id", "code", "title", "start_date", "end_date",
            "duration_days", "predecessor_ids", "version",
        })
        db.execute.assert_not_called()

    @patch("app.planner.membership")
    def test_v2_uses_accepted_progress_and_axis_bounds(self, membership):
        membership.return_value = SimpleNamespace(roles=["Planner"])
        db = MagicMock()
        db.scalars.side_effect = [[work()], [], [
            SimpleNamespace(start_m=0, end_m=200),
        ]]
        db.execute.return_value.all.return_value = [("w1", Decimal("62.75"))]
        result = snapshot(db, "p1", object(), detailed=True)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["tasks"][0]["progress_pct"], 50)
        self.assertEqual(result["pk_start"], 0)
        self.assertEqual(result["pk_end"], 200)
        self.assertFalse(result["capabilities"]["alerts"])
        self.assertFalse(result["capabilities"]["costs"])


if __name__ == "__main__":
    unittest.main()

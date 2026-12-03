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

from fastapi import HTTPException
from pydantic import ValidationError
from app.planner import TaskInput, apply_task_details, schedule_task_details, snapshot


def work(**changes):
    values = dict(id="w1", code="01", title="Work", section="Track",
                  start_date=date(2026, 1, 1), end_date=date(2026, 1, 5),
                  version=1, linear=True, axis_id="a1", start_m=0,
                  end_m=200, unit="м", planned=Decimal("125.500"),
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
            SimpleNamespace(id="a1", name="Track", path="1", start_m=0, end_m=200),
        ]]
        db.execute.return_value.all.return_value = [("w1", Decimal("62.75"))]
        result = snapshot(db, "p1", object(), detailed=True)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["tasks"][0]["progress_pct"], 50)
        self.assertEqual(result["pk_start"], 0)
        self.assertEqual(result["pk_end"], 200)
        self.assertFalse(result["capabilities"]["alerts"])
        self.assertFalse(result["capabilities"]["costs"])


def task_input(**changes):
    return TaskInput(**(dict(code="01", title="Work", start_date="2026-01-01",
                             duration_days=5, version=1) | changes))


class TaskDetailsTest(unittest.TestCase):
    @patch("app.planner.amount", return_value=Decimal("50"))
    def test_plan_changes_preserve_fact_and_geometry(self, amount):
        w = work()
        before, after = apply_task_details(MagicMock(), "p1", w,
                                           task_input(volume="100", section="New"))
        self.assertEqual(before["volume"], 125.5)
        self.assertEqual(after["volume"], 100)
        self.assertEqual(after["actual_volume"], 50)
        self.assertEqual(after["progress_pct"], 50)
        self.assertEqual(w.axis_id, "a1")
        self.assertEqual(w.section, "New")

    @patch("app.planner.amount", return_value=Decimal("50"))
    def test_plan_below_accepted_fact_is_rejected(self, amount):
        w = work()
        with self.assertRaises(HTTPException) as ctx:
            apply_task_details(MagicMock(), "p1", w, task_input(volume="49.999"))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(w.planned, Decimal("125.500"))

    @patch("app.planner.amount", return_value=Decimal("0"))
    def test_geometry_outside_axis_is_rejected(self, amount):
        db = MagicMock()
        db.scalar.return_value = SimpleNamespace(start_m=0, end_m=200)
        with self.assertRaises(HTTPException):
            apply_task_details(db, "p1", work(), task_input(axis_id="a1", pk_start=0, pk_end=201))

    @patch("app.planner.amount", return_value=Decimal("0"))
    def test_history_blocks_change_of_units(self, amount):
        db = MagicMock()
        db.scalar.return_value = "progress-id"
        w = work()
        with self.assertRaises(HTTPException) as ctx:
            apply_task_details(db, "p1", w, task_input(unit="т"))
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(w.unit, "м")

    @patch("app.planner.amount", return_value=Decimal("0"))
    def test_geometry_can_change_without_history(self, amount):
        db = MagicMock()
        db.scalar.side_effect = [SimpleNamespace(start_m=0, end_m=200), None, None, None]
        w = work()
        _, after = apply_task_details(db, "p1", w, task_input(axis_id="a1", pk_start=10, pk_end=190))
        self.assertEqual((after["pk_start"], after["pk_end"]), (10, 190))

    @patch("app.planner.amount", return_value=Decimal("125.500"))
    def test_completed_work_cannot_increase_plan(self, amount):
        with self.assertRaises(HTTPException):
            apply_task_details(MagicMock(), "p1", work(status="completed"), task_input(volume=126))

    def test_direct_progress_percentage_not_accepted(self):
        with self.assertRaises(ValidationError):
            task_input(progress_pct=100)


if __name__ == "__main__":
    unittest.main()

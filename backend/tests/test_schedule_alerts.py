import unittest
from datetime import date

from app.schedule_alerts import build_alerts


def task(**changes):
    return dict(id="w1", code="01", start_date="2026-01-01",
                end_date="2026-01-10", volume=100, actual_volume=0,
                status="planned", actual_start=None, actual_end=None) | changes


def alerts(tasks, day, links=()):
    return build_alerts("p1", tasks, links, date.fromisoformat(day))


def rules(items):
    return {item["rule"] for item in items}


class ScheduleAlertsTest(unittest.TestCase):
    def test_future_and_first_day_are_not_late(self):
        for day in ("2025-12-31", "2026-01-01"):
            self.assertEqual(alerts([task()], day), [])

    def test_finish_due_today_is_not_overdue(self):
        self.assertNotIn("finish_overdue", rules(alerts([task()], "2026-01-10")))

    def test_unfinished_after_deadline_is_critical(self):
        result = alerts([task()], "2026-01-11")
        self.assertEqual(rules(result), {"finish_overdue"})
        self.assertEqual(result[0]["level"], "critical")

    def test_full_volume_without_completion_remains_overdue(self):
        self.assertIn("finish_overdue", rules(alerts([task(actual_volume=100)], "2026-01-11")))

    def test_completed_work_with_full_fact_is_not_overdue(self):
        done = task(status="completed", actual_volume=100, actual_start="2026-01-01",
                    actual_end="2026-01-10")
        self.assertEqual(alerts([done], "2026-01-11"), [])

    def test_completed_work_with_missing_fact_is_flagged(self):
        self.assertIn("completion_mismatch", rules(alerts([task(status="completed")], "2026-01-11")))

    def test_progress_threshold_inclusive_and_unrounded(self):
        for accepted, expected in ((40, True), (40.001, False), (50, False)):
            result = alerts([task(actual_volume=accepted, actual_start="2026-01-01")], "2026-01-06")
            self.assertEqual("linear_progress_lag" in rules(result), expected)

    def test_late_start_with_no_confirmed_fact(self):
        self.assertIn("start_overdue", rules(alerts([task()], "2026-01-02")))

    def test_invalid_volume_does_not_generate_linear_estimate(self):
        for planned, accepted in ((0, 0), (100, 101), (100, -1)):
            result = rules(alerts([task(volume=planned, actual_volume=accepted)], "2026-01-06"))
            self.assertIn("volume_invalid", result)
            self.assertNotIn("linear_progress_lag", result)

    def test_finish_to_start_same_day_is_conflict(self):
        successor = task(id="w2", code="02", start_date="2026-01-10", end_date="2026-01-20")
        link = {"from": "w1", "to": "w2"}
        result = alerts([task(), successor], "2025-12-31", [link])
        self.assertEqual(rules(result), {"planned_fs_overlap"})
        self.assertEqual(result[0]["related_task_id"], "w1")

    def test_next_day_dependency_is_valid(self):
        successor = task(id="w2", code="02", start_date="2026-01-11", end_date="2026-01-20")
        self.assertEqual(alerts([task(), successor], "2025-12-31", [{"from": "w1", "to": "w2"}]), [])

    def test_actual_dependency_violation(self):
        successor = task(id="w2", code="02", start_date="2026-01-11", end_date="2026-01-20",
                         actual_start="2026-01-05")
        self.assertIn("actual_fs_violation", rules(alerts([task(), successor], "2026-01-06",
                                                          [{"from": "w1", "to": "w2"}])))

    def test_invisible_predecessor_does_not_leak(self):
        successor = task(id="w2", code="02", actual_start="2026-01-01")
        self.assertEqual(alerts([successor], "2026-01-01", [{"from": "hidden", "to": "w2"}]), [])

    def test_stable_ids_and_evaluation_date(self):
        first = alerts([task()], "2026-01-11")[0]
        second = alerts([task()], "2026-01-12")[0]
        self.assertEqual(first["id"], second["id"])
        self.assertNotEqual(first["message"], second["message"])
        self.assertEqual(second["evaluated_on"], "2026-01-12")


if __name__ == "__main__":
    unittest.main()

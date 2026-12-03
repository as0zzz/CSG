import unittest
from datetime import date

from app.cpm import Activity, CpmError, Link, WorkingCalendar, calculate, link_violation


def ordinal(value):
    return date.fromisoformat(value).toordinal()


class CpmTests(unittest.TestCase):
    def test_four_types_and_signed_calendar_day_lags(self):
        project_start = ordinal('2026-12-07')
        expected = {
            ('FS', 2): ('2026-12-12', '2026-12-13'),
            ('FS', -1): ('2026-12-09', '2026-12-10'),
            ('SS', 1): ('2026-12-08', '2026-12-09'),
            ('FF', 1): ('2026-12-09', '2026-12-10'),
            ('SF', 2): ('2026-12-08', '2026-12-09'),
        }
        for (kind, lag), dates in expected.items():
            with self.subTest(kind=kind, lag=lag):
                result, _ = calculate([Activity('a', 'A', 3), Activity('b', 'B', 2)],
                                      [Link('a', 'b', kind, lag)], project_start)
                self.assertEqual((result['b']['early_start'], result['b']['early_finish']), dates)

    def test_working_week_exceptions_and_mixed_calendars(self):
        monday = ordinal('2026-12-07')
        saturday = ordinal('2026-12-05')
        calendar = WorkingCalendar(range(5), {monday: False, saturday: True})
        friday = ordinal('2026-12-04')
        self.assertEqual(calendar.count(friday, monday), 2)
        self.assertEqual(calendar.advance(friday, 2), ordinal('2026-12-08'))
        self.assertEqual(calendar.advance(ordinal('2026-12-08'), -2), friday)
        result, _ = calculate([Activity('a', 'A', 3, calendar), Activity('b', 'B', 1)],
                              [Link('a', 'b')], friday)
        self.assertEqual(result['a']['early_finish'], '2026-12-08')
        self.assertEqual(result['b']['early_start'], '2026-12-09')
        self.assertEqual(result['a']['total_float'], 0)

    def test_total_and_free_float_use_separate_backward_bounds(self):
        tasks = [Activity('a', 'A', 3), Activity('b', 'B', 2), Activity('c', 'C', 1), Activity('d', 'D', 1)]
        result, horizon = calculate(tasks, [Link('a', 'b'), Link('c', 'd')], ordinal('2026-12-07'))
        self.assertEqual(date.fromordinal(horizon).isoformat(), '2026-12-11')
        self.assertEqual((result['c']['total_float'], result['c']['free_float']), (3, 0))
        self.assertEqual(result['c']['late_start'], '2026-12-10')
        self.assertEqual((result['d']['total_float'], result['d']['free_float']), (3, 3))

    def test_milestone_and_hard_constraints(self):
        project_start = ordinal('2026-12-07')
        fixed = ordinal('2026-12-09')
        result, _ = calculate(
            [Activity('a', 'A', 0, constraint='must_finish', constraint_day=fixed), Activity('b', 'B', 2)],
            [Link('a', 'b')], project_start,
        )
        self.assertEqual(result['a']['early_start'], result['a']['early_finish'])
        self.assertEqual(result['b']['early_start'], '2026-12-09')
        with self.assertRaisesRegex(CpmError, 'B:'):
            calculate([Activity('a', 'A', 3), Activity('b', 'B', 2, constraint='must_start', constraint_day=fixed)],
                      [Link('a', 'b')], project_start)
        with self.assertRaisesRegex(CpmError, 'A:'):
            calculate([Activity('a', 'A', 0, WorkingCalendar(range(5)), 'must_start', ordinal('2026-12-12'))],
                      [], project_start)

    def test_cycle_is_reported(self):
        with self.assertRaisesRegex(CpmError, 'цикл'):
            calculate([Activity('a', 'A', 2), Activity('b', 'B', 2)],
                      [Link('a', 'b'), Link('b', 'a')], ordinal('2026-12-07'))

    def test_link_diagnostics_follow_the_configured_anchor(self):
        predecessor = {'actual_start': '2026-12-04', 'actual_end': None, 'duration_days': 4}
        successor = {'actual_start': '2026-12-05', 'actual_end': None}
        self.assertFalse(link_violation({'kind': 'SS', 'lag_days': 1}, predecessor, successor, actual=True))
        self.assertTrue(link_violation({'kind': 'SS', 'lag_days': 2}, predecessor, successor, actual=True))
        self.assertFalse(link_violation({'kind': 'FF', 'lag_days': 2}, predecessor, successor, actual=True))

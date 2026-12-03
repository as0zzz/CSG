import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.finance_math import Accrual, budget_for, earned_value, planned_value, sample_dates


class FinanceMathTest(unittest.TestCase):
    def test_budget_distinguishes_zero_from_missing_rate(self):
        self.assertIsNone(budget_for([]))
        self.assertIsNone(budget_for([(4, 25), (2, None)]))
        self.assertEqual(budget_for([(0, None), (4, 0)]), Decimal(0))
        self.assertEqual(budget_for([(3, Decimal('2.25')), (2, 1)]), Decimal('8.75'))

    def test_planned_value_uses_frozen_calendars_and_milestone_date(self):
        start, holiday, finish = (date(2026, 12, day) for day in (4, 7, 8))
        cal = SimpleNamespace(week_minutes=[480, 480, 480, 480, 240, 0, 0],
                              exceptions=[{'date': holiday.isoformat(), 'minutes': 0}])
        self.assertEqual(planned_value(Decimal(1200), start, finish, False, cal, holiday, 720), 400)
        self.assertEqual(planned_value(Decimal(1200), start, finish, False, cal, finish, 720), 1200)
        self.assertEqual(planned_value(Decimal(500), finish, finish, True, None, holiday, 0), 0)
        self.assertEqual(planned_value(Decimal(500), finish, finish, True, None, finish, 0), 500)

    def test_actual_accrual_counts_dated_corrections(self):
        d1, d2, d3 = (date(2026, 12, d) for d in (1, 2, 3))
        ledger = Accrual.from_entries([(d3, Decimal(-3)), (d1, Decimal(7)), (d3, Decimal(1))])
        self.assertEqual(ledger.through(d2), 7)
        self.assertEqual(ledger.through(d3), 5)
        self.assertEqual(earned_value(Decimal(2000), ledger.through(d3), Decimal(10)), 1000)
        self.assertEqual(earned_value(Decimal(2000), Decimal(15), Decimal(10)), 2000)

    def test_plot_samples_always_include_the_report_cutoff(self):
        start, finish, cutoff = date(2020, 1, 1), date(2030, 1, 1), date(2026, 12, 3)
        points = sample_dates(start, finish, cutoff)
        self.assertIn(cutoff, points)
        self.assertEqual((points[0], points[-1]), (start, finish))
        self.assertLessEqual(len(points), 363)

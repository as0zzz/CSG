import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.resource_math import quantity_for, scheduled_minutes


class ResourceMathTest(unittest.TestCase):
    def test_planned_hours_respect_working_week_and_exceptions(self):
        calendar = SimpleNamespace(week_minutes=[480, 480, 480, 480, 360, 0, 0],
                                   exceptions=[{'date': '2026-12-05', 'minutes': 120},
                                               {'date': '2026-12-07', 'minutes': 0}])
        minutes = scheduled_minutes(date(2026, 12, 4), date(2026, 12, 8), calendar)
        self.assertEqual(minutes, 960)
        self.assertEqual(quantity_for(minutes, Decimal('2.5')), Decimal('40.0000'))

    def test_inclusive_daily_calendar_and_milestone(self):
        start = date(2026, 12, 4)
        self.assertEqual(scheduled_minutes(start, date(2026, 12, 6), None), 1440)
        self.assertEqual(scheduled_minutes(start, start, None, milestone=True), 0)

    def test_fractional_hours_use_fixed_decimal_rounding(self):
        self.assertEqual(quantity_for(1, Decimal('1')), Decimal('0.0167'))

"""Cost arithmetic over entered resource quantities and dated progress."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from itertools import accumulate

from .resource_math import scheduled_minutes

ZERO = Decimal(0)
CENT = Decimal('0.01')


def decimal(value):
    return Decimal(str(value))


def money(value):
    return float(value.quantize(CENT, rounding=ROUND_HALF_UP)) if value is not None else None


def budget_for(assignments):
    if not assignments:
        return None
    amount = ZERO
    for quantity, rate in assignments:
        if quantity and rate is None:
            return None
        if rate is not None:
            amount += decimal(quantity) * decimal(rate)
    return amount


@dataclass(frozen=True)
class Accrual:
    dates: tuple = ()
    totals: tuple = ()

    @classmethod
    def from_entries(cls, entries):
        events = sorted(entries, key=lambda event: event[0])
        return cls(tuple(day for day, _ in events), tuple(accumulate(amount for _, amount in events)))

    def through(self, cutoff):
        i = bisect_right(self.dates, cutoff)
        return self.totals[i - 1] if i else ZERO


def planned_value(amount, start, finish, milestone, calendar, cutoff, total_minutes):
    if cutoff < start:
        return ZERO
    if milestone or cutoff >= finish:
        return amount
    if not total_minutes:
        return ZERO
    elapsed = scheduled_minutes(start, cutoff, calendar)
    return amount * elapsed / total_minutes


def earned_value(amount, paid_quantity, total_volume):
    if total_volume <= ZERO:
        return ZERO
    return amount * min(Decimal(1), max(ZERO, paid_quantity / total_volume))


def sample_dates(first: date, last: date, cutoff: date):
    start, end = first.toordinal(), last.toordinal()
    step = max(1, (end - start + 359) // 360)
    dates = set(range(start, end + 1, step)) | {start, end, cutoff.toordinal()}
    return [date.fromordinal(day) for day in sorted(dates)]

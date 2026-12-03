"""Uniform resource demand measured in the task's scheduled working hours."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

QUANTITY = Decimal('0.0001')
BASE_WEEK = (480,) * 7


def scheduled_minutes(start, end, calendar, *, milestone=False):
    if milestone:
        return 0
    pattern = calendar.week_minutes if calendar is not None else BASE_WEEK
    weeks, remainder = divmod((end - start).days + 1, 7)
    total = weeks * sum(pattern)
    total += sum(pattern[(start.weekday() + days) % 7] for days in range(remainder))
    for exception in calendar.exceptions if calendar is not None else ():
        day = date.fromisoformat(exception['date'])
        if start <= day <= end:
            total += exception['minutes'] - pattern[day.weekday()]
    return total


def quantity_for(minutes, intensity):
    return (Decimal(minutes) * intensity / 60).quantize(QUANTITY, rounding=ROUND_HALF_UP)

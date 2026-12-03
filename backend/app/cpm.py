"""Day-granularity CPM with working calendars and signed calendar-day lags."""
from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date

MIN_DAY, MAX_DAY = date.min.toordinal(), date.max.toordinal()


class CpmError(ValueError):
    pass


class WorkingCalendar:
    def __init__(self, weekdays=range(7), exceptions=None):
        self.weekdays = frozenset(weekdays)
        if not self.weekdays:
            raise CpmError('Календарь должен содержать рабочий день')
        self.exceptions = exceptions or {}
        self.exception_days = sorted(self.exceptions)

    def is_open(self, day):
        return self.exceptions.get(day, (day - 1) % 7 in self.weekdays)

    def align(self, day, sign=1):
        while MIN_DAY <= day <= MAX_DAY:
            if self.is_open(day):
                return day
            day += sign
        raise CpmError('Расчёт выходит за допустимый диапазон дат')

    def count(self, first, last):
        if first > last:
            return 0
        weeks, remainder = divmod(last - first + 1, 7)
        total = weeks * len(self.weekdays)
        total += sum((first - 1 + offset) % 7 in self.weekdays for offset in range(remainder))
        lo = bisect_left(self.exception_days, first)
        hi = bisect_right(self.exception_days, last)
        for day in self.exception_days[lo:hi]:
            total += int(self.exceptions[day]) - int((day - 1) % 7 in self.weekdays)
        return total

    def advance(self, day, workdays):
        if not workdays:
            return day
        if len(self.weekdays) == 7 and not self.exceptions:
            return self.align(day + workdays)
        sign = 1 if workdays > 0 else -1
        target = abs(workdays)
        limit = MAX_DAY - day if sign > 0 else day - MIN_DAY

        def distance(delta):
            return self.count(day + 1, day + delta) if sign > 0 else self.count(day - delta, day - 1)

        high = min(limit, max(1, target * 7 // len(self.weekdays) + 7))
        while high < limit and distance(high) < target:
            high = min(limit, high * 2)
        if distance(high) < target:
            raise CpmError('Расчёт выходит за допустимый диапазон дат')
        low = 1
        while low < high:
            middle = (low + high) // 2
            if distance(middle) < target:
                low = middle + 1
            else:
                high = middle
        return day + sign * low


EVERY_DAY = WorkingCalendar()


@dataclass(frozen=True)
class Activity:
    id: str
    code: str
    duration: int
    calendar: WorkingCalendar = EVERY_DAY
    constraint: str | None = None
    constraint_day: int | None = None

    def finish(self, start):
        return self.calendar.advance(start, max(0, self.duration - 1))

    def start_from_finish(self, finish, sign):
        finish = self.calendar.align(finish, sign)
        return self.calendar.advance(finish, -max(0, self.duration - 1))

    def bounds(self, project_start):
        floor = self.calendar.align(project_start)
        ceiling = MAX_DAY
        if self.constraint in ('start_no_earlier', 'must_start'):
            floor = max(floor, self.calendar.align(self.constraint_day))
        if self.constraint in ('start_no_later', 'must_start'):
            ceiling = self.calendar.align(self.constraint_day, -1)
        if self.constraint in ('finish_no_earlier', 'must_finish'):
            floor = max(floor, self.start_from_finish(self.constraint_day, 1))
        if self.constraint in ('finish_no_later', 'must_finish'):
            ceiling = self.start_from_finish(self.constraint_day, -1)
        return floor, ceiling


@dataclass(frozen=True)
class Link:
    predecessor: str
    successor: str
    kind: str = 'FS'
    lag: int = 0

    def requirement(self, predecessor, start, finish):
        anchor = finish if self.kind[0] == 'F' else start
        # A regular activity occupies its final date. A milestone is an instant.
        fs_gap = int(self.kind == 'FS' and predecessor.duration > 0)
        return anchor + fs_gap + self.lag

    def successor_floor(self, predecessor, successor, dates):
        bound = self.requirement(predecessor, *dates)
        if self.kind[1] == 'S':
            return successor.calendar.align(bound)
        return successor.start_from_finish(bound, 1)

    def predecessor_ceiling(self, predecessor, dates):
        anchor = dates[0] if self.kind[1] == 'S' else dates[1]
        fs_gap = int(self.kind == 'FS' and predecessor.duration > 0)
        bound = anchor - self.lag - fs_gap
        if self.kind[0] == 'S':
            return predecessor.calendar.align(bound, -1)
        return predecessor.start_from_finish(bound, -1)


def link_violation(link, previous, task, *, actual=False):
    kind = link.get('kind', 'FS')
    prefix = 'actual_' if actual else ''
    suffix = '' if actual else '_date'
    anchor = previous.get(f"{prefix}{'start' if kind[0] == 'S' else 'end'}{suffix}")
    dependent = task.get(f"{prefix}{'start' if kind[1] == 'S' else 'end'}{suffix}")
    if not dependent:
        return False
    if not anchor:
        return True
    anchor = date.fromisoformat(anchor) if isinstance(anchor, str) else anchor
    dependent = date.fromisoformat(dependent) if isinstance(dependent, str) else dependent
    occupied_finish = kind == 'FS' and previous.get('duration_days') != 0
    lag = link.get('lag_days', 0) + int(occupied_finish)
    return dependent.toordinal() < anchor.toordinal() + lag


def calculate(activities, links, project_start):
    tasks = {item.id: item for item in activities}
    incoming, outgoing = defaultdict(list), defaultdict(list)
    remaining = dict.fromkeys(tasks, 0)
    for link in links:
        incoming[link.successor].append(link)
        outgoing[link.predecessor].append(link)
        remaining[link.successor] += 1
    queue = deque(task_id for task_id, count in remaining.items() if not count)
    order, early, upper = [], {}, {}
    while queue:
        task_id = queue.popleft()
        item = tasks[task_id]
        floor, upper[task_id] = item.bounds(project_start)
        for link in incoming[task_id]:
            floor = max(floor, link.successor_floor(tasks[link.predecessor], item, early[link.predecessor]))
        if floor > upper[task_id]:
            raise CpmError(f'{item.code}: зависимости и ограничения не оставляют допустимой даты')
        early[task_id] = (floor, item.finish(floor))
        order.append(task_id)
        for link in outgoing[task_id]:
            remaining[link.successor] -= 1
            if not remaining[link.successor]:
                queue.append(link.successor)
    if len(order) != len(tasks):
        raise CpmError('В графике есть цикл зависимостей')

    horizon = max((finish for _, finish in early.values()), default=project_start)
    late, records = {}, {}
    for task_id in reversed(order):
        item = tasks[task_id]
        ceiling = min(upper[task_id], item.start_from_finish(horizon, -1))
        free = ceiling
        for link in outgoing[task_id]:
            ceiling = min(ceiling, link.predecessor_ceiling(item, late[link.successor]))
            free = min(free, link.predecessor_ceiling(item, early[link.successor]))
        late[task_id] = (ceiling, item.finish(ceiling))
        start, finish = early[task_id]
        records[task_id] = {
            'early_start': date.fromordinal(start).isoformat(),
            'early_finish': date.fromordinal(finish).isoformat(),
            'late_start': date.fromordinal(ceiling).isoformat(),
            'late_finish': date.fromordinal(late[task_id][1]).isoformat(),
            'total_float': item.calendar.count(start + 1, ceiling),
            'free_float': item.calendar.count(start + 1, free),
        }
    return records, horizon

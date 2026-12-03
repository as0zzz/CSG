"""Financial projections built from resource usage and accepted construction progress."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from .baselines import active_baselines, budget_by_work, compare_matches, scoped_works, visible_baseline_tasks
from .db import session
from .finance_math import Accrual, ZERO, earned_value, money, planned_value, sample_dates
from .models import Progress, Project, ResourceAssignment, ResourceUsage
from .resource_math import scheduled_minutes
from .resources import project_today, project_zone
from .schedule_registry import resolve_graph
from .security import current, membership

router = APIRouter(prefix='/api/projects/{pid}/financials', tags=['Освоенный объём'])


@dataclass(frozen=True)
class Spending:
    known: Accrual = Accrual()
    unpriced: Accrual = Accrual()
    reported: Accrual = Accrual()


@dataclass(frozen=True)
class BaselineValue:
    budget: Decimal | None
    start: date
    finish: date
    milestone: bool
    calendar: object
    minutes: int
    volume: Decimal
    quantity: Accrual
    compatible: bool

    def values(self, cutoff):
        used = self.quantity.through(cutoff)
        if self.budget is None:
            return None, None
        pv = planned_value(self.budget, self.start, self.finish, self.milestone, self.calendar,
                           cutoff, self.minutes)
        ev = earned_value(self.budget, used, self.volume) if self.compatible else None
        return pv, ev


def spending_by_work(db, work_ids):
    if not work_ids:
        return {}, {}
    query = select(ResourceAssignment.id, ResourceAssignment.work_id, ResourceUsage.used_on, ResourceUsage.delta, ResourceUsage.rate_at_entry).join(
        ResourceUsage, ResourceUsage.assignment_id == ResourceAssignment.id
    ).where(ResourceAssignment.work_id.in_(work_ids))
    known, unknown, appeared = defaultdict(list), defaultdict(list), defaultdict(dict)
    for aid, work_id, day, quantity, rate in db.execute(query):
        if rate is None:
            unknown[work_id].append((day, quantity))
        else:
            known[work_id].append((day, quantity * rate))
        appeared[work_id][aid] = min(day, appeared[work_id].get(aid, day))
    allocated = dict(db.execute(select(ResourceAssignment.work_id, func.count()).where(
        ResourceAssignment.work_id.in_(work_ids), ResourceAssignment.archived_at.is_(None))
        .group_by(ResourceAssignment.work_id)).all())
    return {wid: Spending(Accrual.from_entries(known[wid]), Accrual.from_entries(unknown[wid]),
                          Accrual.from_entries([(day, Decimal(1)) for day in dates.values()]))
            for wid, dates in appeared.items()}, allocated


def progress_by_work(db, project, graph, works):
    if not works:
        return {}
    timezone = project_zone(project)
    if graph is not None:
        captured = graph.created_at.astimezone(timezone).date()
        return {work.id: Accrual.from_entries([(captured, work.reference_actual)]) for work in works if work.reference_actual}
    quantities = defaultdict(list)
    query = select(Progress.work_id, Progress.created_at, Progress.delta).where(Progress.project_id == project.id,
                                                                   Progress.work_id.in_([work.id for work in works]))
    for work_id, timestamp, delta in db.execute(query):
        quantities[work_id].append((timestamp.astimezone(timezone).date(), delta))
    return {work_id: Accrual.from_entries(events) for work_id, events in quantities.items()}


def actual_cost(ledger, cutoff, *, allocated, progress):
    reported = ledger.reported.through(cutoff)
    if not reported and (not allocated or progress > ZERO):
        return None, False
    complete = ledger.unpriced.through(cutoff) == ZERO and (reported >= allocated or progress <= ZERO)
    return ledger.known.through(cutoff), complete


def apply_task_costs(db, project, tasks):
    ids = [task['id'] for task in tasks]
    budgets = budget_by_work(db, ids)
    ledger, allocated = spending_by_work(db, ids)
    cutoff = project_today(project)
    for task in tasks:
        wid = task['id']
        amount, complete = actual_cost(ledger.get(wid, Spending()), cutoff, allocated=allocated.get(wid, 0),
                                       progress=Decimal(str(task['actual_volume'])))
        task['cost_plan'] = money(budgets[wid])
        task['cost_actual'] = money(amount) if complete else None


def prepare_baseline(baseline, past, works, quantities):
    calendars = {key: SimpleNamespace(**value) for key, value in baseline.snapshot['calendars'].items()}
    prepared = []
    for frozen, work, _ in compare_matches(past, works):
        if frozen is None:
            continue
        first, last = date.fromisoformat(frozen['start']), date.fromisoformat(frozen['finish'])
        calendar = calendars.get(frozen['calendar_id'])
        progress = quantities.get(work.id, Accrual()) if work is not None else Accrual()
        compatible = work is None or work.unit == frozen['unit']
        prepared.append(BaselineValue(
            Decimal(frozen['budget']) if frozen['budget'] is not None else None, first, last, frozen['milestone'],
            calendar, scheduled_minutes(first, last, calendar, milestone=frozen['milestone']),
            Decimal(frozen['planned_volume']), progress, compatible,
        ))
    return prepared


def calculate_financials(baseline, past, works, quantities, usage, allocated, cutoff):
    prepared = prepare_baseline(baseline, past, works, quantities) if baseline is not None else []
    spent_works = [work for work in works if not work.archived or work.id in usage]
    earlier = [work.start_date for work in spent_works] + [item.start for item in prepared]
    earlier += [series.dates[0] for series in quantities.values() if series.dates and series.dates[0] <= cutoff]
    earlier += [row.reported.dates[0] for row in usage.values() if row.reported.dates and row.reported.dates[0] <= cutoff]
    first = min([cutoff, *earlier])
    last = max([cutoff, *(item.finish for item in prepared)])
    points = []
    summary = {}
    for current in sample_dates(first, last, cutoff):
        pairs = [item.values(current) for item in prepared]
        pv = [pair[0] for pair in pairs if pair[0] is not None]
        ev = [pair[1] for pair in pairs if pair[1] is not None] if current <= cutoff else []
        actual = []
        if current <= cutoff:
            for work in spent_works:
                actual.append(actual_cost(usage.get(work.id, Spending()), current, allocated=allocated.get(work.id, 0),
                                          progress=quantities.get(work.id, Accrual()).through(current)))
        ac = [amount for amount, _ in actual if amount is not None]
        point = {'date': current.isoformat(), 'pv': money(sum(pv, ZERO)) if pv else None,
                 'ev': money(sum(ev, ZERO)) if ev else None, 'ac': money(sum(ac, ZERO)) if ac else None}
        points.append(point)
        if current == cutoff:
            complete = {'pv': bool(pv) and len(pv) == len(prepared), 'ev': bool(ev) and len(ev) == len(prepared),
                        'ac': bool(actual) and all(complete for _, complete in actual)}
            pv_total, ev_total, ac_total = (sum(values, ZERO) for values in (pv, ev, ac))
            summary = {
                **point, 'complete': complete,
                'missing': {'pv': len(prepared) - len(pv), 'ev': len(prepared) - len(ev),
                            'ac': sum(not marker for _, marker in actual)},
                'sv': money(ev_total - pv_total) if complete['ev'] and complete['pv'] else None,
                'cv': money(ev_total - ac_total) if complete['ev'] and complete['ac'] else None,
                'spi': float(ev_total / pv_total) if complete['ev'] and complete['pv'] and pv_total else None,
                'cpi': float(ev_total / ac_total) if complete['ev'] and complete['ac'] and ac_total else None,
            }
    return {'as_of': cutoff.isoformat(), 'baseline_name': baseline.name if baseline else None,
            'summary': summary, 'points': points}


@router.get('')
def financials(pid: str, as_of: date | None = None, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    selected = resolve_graph(db, pid, graph)
    project = db.get(Project, pid)
    cutoff = as_of or project_today(project)
    baseline = next((row for row in active_baselines(db, pid, graph) if row.slot == 1), None)
    past = visible_baseline_tasks(baseline, member) if baseline is not None else []
    works = scoped_works(db, pid, graph, member, archived=True)
    quantities = progress_by_work(db, project, selected, works)
    usage, allocated = spending_by_work(db, [work.id for work in works])
    return calculate_financials(baseline, past, works, quantities, usage, allocated, cutoff)

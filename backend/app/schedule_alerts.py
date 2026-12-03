"""Read-only schedule diagnostics; no simulated data or persistent acknowledgements."""
from datetime import date
from decimal import Decimal
from hashlib import sha256

from .cpm import link_violation

# Calendar-day linear progress is an estimate, not an approved daily plan.
DELAY_THRESHOLD_PP = Decimal("10")
LEVEL_ORDER = {"critical": 0, "warning": 1, "info": 2}


def build_alerts(project_id, tasks, links, as_of: date):
    by_id = {task["id"]: task for task in tasks}
    alerts = []

    def add(task, kind, rule, level, message, related=None):
        # Identity depends on the condition, not on the time or changing message.
        key = "|".join((project_id, task["id"], rule, related or ""))
        alerts.append({
            "id": sha256(key.encode()).hexdigest(),
            "task_id": task["id"],
            "related_task_id": related,
            "kind": kind,
            "rule": rule,
            "level": level,
            "message": message,
            "evaluated_on": as_of.isoformat(),
            "acknowledged": False,
        })

    for task in tasks:
        start = date.fromisoformat(task["start_date"])
        end = date.fromisoformat(task["end_date"])
        planned = Decimal(str(task["volume"]))
        actual = Decimal(str(task["actual_volume"]))
        completed = task["status"] == "completed"
        code = task["code"]

        invalid_volume = planned <= 0 or actual < 0 or actual > planned
        if invalid_volume:
            add(task, "progress", "volume_invalid", "critical",
                f"{code}: некорректное соотношение планового и принятого объёмов")
        if completed and (actual != planned or not task.get("actual_end")):
            add(task, "progress", "completion_mismatch", "critical",
                f"{code}: статус завершения не подтверждён датой и полным принятым объёмом")

        if completed:
            continue
        if as_of > end:
            add(task, "deadline", "finish_overdue", "critical",
                f"{code}: срок окончания просрочен на {(as_of - end).days} дн.; работа не завершена")
        elif as_of > start and not task.get("actual_start") and actual == 0:
            add(task, "delay", "start_overdue", "warning",
                f"{code}: плановое начало прошло, фактическое начало и принятый объём отсутствуют")

        # Compare completed calendar days, not the unfinished current day.
        duration = (end - start).days + 1
        if not invalid_volume and duration > 0 and start < as_of <= end:
            expected = Decimal((as_of - start).days) / duration * 100
            actual_pct = actual / planned * 100
            gap = expected - actual_pct
            if gap >= DELAY_THRESHOLD_PP:
                add(task, "delay", "linear_progress_lag", "warning",
                    f"{code}: принятый объём отстаёт от равномерной оценки на {gap:.1f} п.п. "
                    f"(оценка {expected:.1f}%, факт {actual_pct:.1f}%)")

    for link in links:
        previous = by_id.get(link["from"])
        task = by_id.get(link["to"])
        if previous is None or task is None:
            continue
        kind = link.get("kind", "FS")
        lag = link.get("lag_days", 0)
        edge = f'{kind} {lag:+d} дн. с работой {previous["code"]}'
        if link_violation(link, previous, task):
            rule = "planned_fs_overlap" if kind == "FS" else f"planned_{kind.lower()}_violation"
            add(task, "conflict", rule, "critical", f'{task["code"]}: нарушена плановая связь {edge}', previous["id"])
        if link_violation(link, previous, task, actual=True):
            add(task, "conflict", f"actual_{kind.lower()}_violation", "warning",
                f'{task["code"]}: фактические даты не подтверждают связь {edge}', previous["id"])

    return sorted(alerts, key=lambda a: (LEVEL_ORDER[a["level"]], by_id[a["task_id"]]["code"], a["rule"], a["id"]))

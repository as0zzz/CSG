import { day, ProjectCalendar, Task, workingMinutes } from "./schedule";

type UsageRow = {
  key: string; name: string; unit: string; daily: number[]; limit: (date: number) => number | null;
};

export function resourceLoad(tasks: Task[], calendars: ProjectCalendar[], first: number, span: number) {
  const byCalendar = new Map(calendars.map((calendar) => [calendar.id, calendar]));
  const rows = new Map<string, UsageRow>();
  for (const task of tasks) {
    if (!task.resource_assignments?.length) continue;
    const start = day(task.start_date), finish = day(task.end_date);
    const workCalendar = byCalendar.get(task.calendar_id ?? "");
    const workDates: { date: number; minutes: number }[] = [];
    for (let date = start; date <= finish; date++) {
      if (task.duration_days === 0) break;
      const minutes = workingMinutes(date, workCalendar);
      if (minutes > 0) workDates.push({ date, minutes });
    }
    // A milestone with an explicitly entered resource volume occupies its date.
    if (!workDates.length) workDates.push({ date: start, minutes: 1 });
    const total = workDates.reduce((value, item) => value + item.minutes, 0);
    for (const assignment of task.resource_assignments) {
      const key = assignment.resource_id ?? assignment.role_id ?? assignment.id;
      let row = rows.get(key);
      if (!row) {
        const calendar = byCalendar.get(assignment.resource_calendar_id ?? "");
        const rate = assignment.capacity;
        const limit = (date: number) => {
          const minutes = workingMinutes(date, calendar);
          if (!minutes) return 0;
          return rate === null ? null : rate * minutes / 60;
        };
        row = { key, name: assignment.name, unit: assignment.unit, daily: Array(span).fill(0), limit };
        rows.set(key, row);
      }
      for (const { date, minutes } of workDates) {
        const index = date - first;
        if (index >= 0 && index < span) row.daily[index] += assignment.planned_qty * minutes / total;
      }
    }
  }
  return [...rows.values()];
}

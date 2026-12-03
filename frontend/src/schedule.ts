import type { ResourceAssignment } from "./resourceTypes";

export interface Task {
  id: string;
  code: string;
  title: string;
  section: string;
  wbs_id?: string | null;
  start_date: string;
  end_date: string;
  duration_days: number;
  predecessor_ids: string[];
  predecessor_links?: PredecessorLink[];
  calendar_id?: string | null;
  constraint_type?: ConstraintType | null;
  constraint_date?: string | null;
  version: number;
  /* ── линейный пикетаж и прогресс ── */
  pk_start: number;    // пикет начала участка (метры от ПК 0)
  pk_end: number;      // пикет конца участка
  progress_pct: number; // процент завершения 0–100
  unit: string;        // единица измерения (м, м², м³, шт)
  volume: number;      // плановый объём
  actual_volume: number; // фактический объём
  cost_plan?: number | null;  // плановая стоимость, руб.
  cost_actual?: number | null; // фактическая стоимость, руб.
  baseline_dates?: { slot: number; name: string; start: string; finish: string }[];
  resource_name?: string; // бригада / ресурс
  resource_units?: number; // кол-во единиц ресурса в смену
  resource_assignments?: ResourceAssignment[];
  status?: "planned" | "in_progress" | "suspended" | "completed";
  actual_start?: string | null;
}
export type LinkKind = "FS" | "SS" | "FF" | "SF";
export type PredecessorLink = { predecessor_id: string; kind: LinkKind; lag_days: number };
export type ScheduleLink = { id: string; from: string; to: string; kind?: LinkKind; lag_days?: number };
export type ConstraintType = "start_no_earlier" | "start_no_later" | "finish_no_earlier" | "finish_no_later" | "must_start" | "must_finish";
export const LINK_LABELS: Record<LinkKind, string> = {
  FS: "Окончание → начало",
  SS: "Начало → начало",
  FF: "Окончание → окончание",
  SF: "Начало → окончание",
};
export const CONSTRAINT_LABELS: Record<ConstraintType, string> = {
  start_no_earlier: "Начало не ранее",
  start_no_later: "Начало не позднее",
  finish_no_earlier: "Окончание не ранее",
  finish_no_later: "Окончание не позднее",
  must_start: "Фиксированное начало",
  must_finish: "Фиксированное окончание",
};
export type ProjectCalendar = {
  id: string;
  name: string;
  week_minutes: number[];
  exceptions: { date: string; minutes: number }[];
  is_default: boolean;
  version: number;
};
export type CpmAnalysis = {
  tasks: Record<string, {
    early_start: string; early_finish: string; late_start: string; late_finish: string; total_float: number; free_float: number;
  }>;
  duration_days: number | null;
  conflicts: { from: string; to: string }[];
  error?: string;
};
export interface WbsNode {
  id: string;
  parent_id: string | null;
  code: string;
  name: string;
  position: number;
  version: number;
  archived_at: string | null;
}
export interface Alert {
  id: string;
  level: "critical" | "warning" | "info";
  kind: string;       // "deadline" | "conflict" | "delay" | "progress" | "module"
  task_id: string;
  message: string;
  created_at: string;
  acknowledged: boolean;
}
export interface AlertEvaluation {
  alerts: Alert[];
  alerts_meta: {
    evaluated_on: string;
    timezone: string;
    delay_threshold_pp: number;
    mode: string;
  };
}
export interface ProjectModule {
  id: string;
  name: string;
  kind: "ksg" | "cv" | "gnss" | "telemetry" | "reports" | "custom";
  enabled: boolean;
  status: "active" | "pending" | "error";
  locked?: boolean;
  description?: string;
  config: Record<string, unknown>;
}
export interface Schedule {
  project_id: string;
  graph_id?: string | null;
  project: {
    id: string;
    code: string;
    name: string;
    start_date: string;
    pk_start: number;   // начальный пикет проекта
    pk_end: number;     // конечный пикет проекта
  };
  tasks: Task[];
  links: ScheduleLink[];
  alerts: Alert[];
  alerts_meta?: AlertEvaluation["alerts_meta"];
  modules: ProjectModule[];
  wbs?: WbsNode[];
  cpm?: CpmAnalysis;
  calendars?: ProjectCalendar[];
  calculation_start?: string;
  editable: boolean;
}
export const DAY = 86400000;
export const day = (value: string) => Date.parse(value + "T00:00:00Z") / DAY;
export const iso = (value: number) =>
  new Date(value * DAY).toISOString().slice(0, 10);
export const shift = (value: string, delta: number) => iso(day(value) + delta);
export const dateLabel = (value: string) =>
  new Date(value + "T12:00:00Z").toLocaleDateString("ru-RU", {
    day: "2-digit",
    month: "short",
    timeZone: "UTC",
  });
export function sorted(tasks: Task[]) {
  return [...tasks].sort((a, b) =>
    a.code.localeCompare(b.code, "ru", { numeric: true }),
  );
}

/** Calendar-day finish-to-start CPM; manual delays are shown separately as conflicts. */
export function analyze(tasks: Task[], cpm?: CpmAnalysis) {
  const byId = new Map(tasks.map((t) => [t.id, t])),
    order: string[] = [],
    visited = new Set<string>(),
    visiting = new Set<string>();
  const visit = (id: string) => {
    if (visiting.has(id)) throw new Error("Цикл зависимостей");
    if (visited.has(id)) return;
    visiting.add(id);
    byId
      .get(id)
      ?.predecessor_ids.filter((p) => byId.has(p))
      .forEach(visit);
    visiting.delete(id);
    visited.add(id);
    order.push(id);
  };
  tasks.forEach((t) => visit(t.id));
  const early = new Map<string, number>(),
    finish = new Map<string, number>(),
    rank = new Map<string, number>();
  order.forEach((id) => {
    const t = byId.get(id)!;
    early.set(
      id,
      Math.max(0, ...t.predecessor_ids.map((p) => finish.get(p) || 0)),
    );
    finish.set(id, early.get(id)! + t.duration_days);
    rank.set(
      id,
      Math.max(
        0,
        ...t.predecessor_ids
          .filter((p) => byId.has(p))
          .map((p) => (rank.get(p) || 0) + 1),
      ),
    );
  });
  const duration = Math.max(0, ...finish.values()),
    late = new Map<string, number>(),
    critical = new Set<string>();
  [...order].reverse().forEach((id) => {
    const successors = tasks.filter((t) => t.predecessor_ids.includes(id));
    const latestFinish = successors.length
      ? Math.min(...successors.map((t) => late.get(t.id)!))
      : duration;
    late.set(id, latestFinish - byId.get(id)!.duration_days);
    if (late.get(id) === early.get(id)) critical.add(id);
  });
  const conflicts = tasks.flatMap((t) =>
    t.predecessor_ids
      .filter(
        (p) => byId.has(p) && day(t.start_date) <= day(byId.get(p)!.end_date),
      )
      .map((p) => ({ from: p, to: t.id })),
  );
  const totalFloat = new Map<string, number>();
  order.forEach((id) => {
    totalFloat.set(id, (late.get(id) ?? 0) - (early.get(id) ?? 0));
  });
  if (cpm) {
    critical.clear();
    totalFloat.clear();
    for (const [id, timing] of Object.entries(cpm.tasks)) {
      if (timing.total_float === 0) critical.add(id);
      totalFloat.set(id, timing.total_float);
    }
  }
  return { critical, duration: cpm ? cpm.duration_days ?? 0 : duration, rank, conflicts: cpm?.conflicts ?? conflicts,
    order, early, late, finish, totalFloat };
}

const calendarOverrides = new WeakMap<ProjectCalendar, Map<number, number>>();
export function workingMinutes(value: number, calendar?: ProjectCalendar) {
  if (!calendar) return 480;
  let overrides = calendarOverrides.get(calendar);
  if (!overrides) {
    overrides = new Map(calendar.exceptions.map((item) => [day(item.date), item.minutes]));
    calendarOverrides.set(calendar, overrides);
  }
  const weekday = ((value + 3) % 7 + 7) % 7;
  return overrides.get(value) ?? calendar.week_minutes[weekday];
}

export function workingDay(value: number, calendar?: ProjectCalendar) {
  return workingMinutes(value, calendar) > 0;
}

function align(value: number, direction: number, calendar?: ProjectCalendar) {
  while (!workingDay(value, calendar)) value += direction;
  return value;
}

function finishDay(first: number, duration: number, calendar?: ProjectCalendar) {
  if (!calendar) return first + Math.max(0, duration - 1);
  let last = first;
  for (let count = 1; count < duration; count++) last = align(last + 1, 1, calendar);
  return last;
}

export function plannedEnd(start: string, duration: number, calendar?: ProjectCalendar) {
  const first = day(start);
  if (!Number.isFinite(first) || !Number.isInteger(duration) || duration < 0 || duration > 3650 || !workingDay(first, calendar)) return null;
  return iso(finishDay(first, duration, calendar));
}

export function taskPlacement(task: Task, delta: number, mode: string, calendar?: ProjectCalendar) {
  if (!delta) return { start_date: task.start_date, end_date: task.end_date, duration_days: task.duration_days };
  let first = day(task.start_date);
  let last = day(task.end_date);
  let duration = task.duration_days;
  if (mode === "move") {
    first = align(first + delta, Math.sign(delta) || 1, calendar);
    last = finishDay(first, duration, calendar);
  } else if (duration > 0) {
    if (mode === "end") {
      first = align(first, 1, calendar);
      last = Math.max(first, align(last + delta, Math.sign(delta) || 1, calendar));
    } else {
      last = align(last, -1, calendar);
      first = Math.min(last, align(first + delta, Math.sign(delta) || 1, calendar));
    }
    duration = 0;
    for (let value = first; value <= last; value++) if (workingDay(value, calendar)) duration++;
  }
  return { start_date: iso(first), end_date: iso(last), duration_days: duration };
}

export function plannedLinkConflict(link: ScheduleLink, from: Task, to: Task) {
  const kind = link.kind ?? "FS";
  const anchor = day(kind[0] === "S" ? from.start_date : from.end_date);
  const dependent = day(kind[1] === "S" ? to.start_date : to.end_date);
  const gap = kind === "FS" && from.duration_days > 0 ? 1 : 0;
  return dependent < anchor + gap + (link.lag_days ?? 0);
}

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  BarChart3,
  ChevronDown,
  ChevronRight,
  Columns3,
  GitBranch,
  HelpCircle,
  Layers,
  Maximize2,
  Minimize2,
  Network,
  RefreshCw,
  SlidersHorizontal,
  Table2,
  TrendingUp,
  X,
} from "lucide-react";
import { CpmAnalysis, ProjectCalendar, Task, WbsNode, analyze, dateLabel, day, iso, sorted } from "./schedule";
import { resourceLoad } from "./resourceLoad";
import FinancialAnalysis from "./FinancialAnalysis";
import { activeWbsRows, wbsForecast } from "./wbs";

export type TableColumnKey = "cost" | "volume" | "hours" | "float" | "resource";

export type PanelKey =
  | "wbsTable"
  | "wbsTree"
  | "phaseNetwork"
  | "resources"
  | "scurve"
  | "montecarlo";

export type PanelPlacement = "above" | "below" | "floating";

export interface PanelState {
  key: PanelKey;
  enabled: boolean;
  placement: PanelPlacement;
  x: number;
  y: number;
}

export const TABLE_COLUMNS_CATALOG: {
  key: TableColumnKey;
  label: string;
  width: number;
}[] = [
  { key: "cost", label: "Расходы [План / Факт]", width: 112 },
  { key: "volume", label: "Объём [План / Факт]", width: 108 },
  { key: "hours", label: "Часы", width: 54 },
  { key: "float", label: "Резерв", width: 56 },
  { key: "resource", label: "Бригада / Ресурс", width: 132 },
];

export const PANEL_CATEGORIES: {
  id: string;
  title: string;
  items: { key: PanelKey; label: string; hint: string; Icon: typeof Table2 }[];
}[] = [
  {
    id: "structure",
    title: "Структура и сети",
    items: [
      {
        key: "wbsTable",
        label: "Иерархия фаз (WBS)",
        hint: "Сворачиваемые фазы, стоимость, объём и мини-Гант",
        Icon: Table2,
      },
      {
        key: "wbsTree",
        label: "Объектная структура (Дерево)",
        hint: "Иерархическое дерево проекта по фазам",
        Icon: Network,
      },
      {
        key: "phaseNetwork",
        label: "Сетевая диаграмма по фазам",
        hint: "Узлы работ в блоках фаз",
        Icon: GitBranch,
      },
    ],
  },
  {
    id: "resources_cost",
    title: "Ресурсы и стоимость (EVM)",
    items: [
      {
        key: "resources",
        label: "Загрузка ресурсов",
        hint: "Гистограмма занятости бригад и техники",
        Icon: Layers,
      },
      {
        key: "scurve",
        label: "S-кривая стоимости",
        hint: "Накопительные кривые PV, EV, AC",
        Icon: TrendingUp,
      },
    ],
  },
  {
    id: "risks",
    title: "Риски и прогноз",
    items: [
      {
        key: "montecarlo",
        label: "Анализ рисков (Монте-Карло)",
        hint: "Плотность и S-кривая вероятности сроков и стоимости",
        Icon: BarChart3,
      },
    ],
  },
];

export function initialPanelsState(): PanelState[] {
  return [
    { key: "wbsTable", enabled: false, placement: "below", x: 60, y: 120 },
    { key: "wbsTree", enabled: false, placement: "below", x: 90, y: 140 },
    { key: "phaseNetwork", enabled: false, placement: "below", x: 120, y: 160 },
    { key: "resources", enabled: false, placement: "below", x: 150, y: 180 },
    { key: "scurve", enabled: false, placement: "below", x: 180, y: 200 },
    { key: "montecarlo", enabled: false, placement: "below", x: 210, y: 220 },
  ];
}

const PHASE_COLORS: Record<string, string> = {
  Подготовка: "#0f766e",
  "Земляные работы": "#b45309",
  "Верхнее строение пути": "#1d4ed8",
  "СЦБ и связь": "#6d28d9",
  "Контроль и приёмка": "#15803d",
};

function phaseColor(section: string): string {
  return PHASE_COLORS[section] || "#335f40";
}

export function fmtMoney(val: number): string {
  return new Intl.NumberFormat("ru-RU").format(Math.round(val)) + " ₽";
}

export function fmtMoneyShort(val: number): string {
  if (val >= 1_000_000) return (val / 1_000_000).toFixed(2) + "М ₽";
  if (val >= 1_000) return Math.round(val / 1_000) + "к ₽";
  return Math.round(val) + " ₽";
}

export function taskCostPlan(t: Task): number {
  return t.cost_plan === undefined ? Math.max(150000, t.duration_days * 180000) : t.cost_plan ?? 0;
}

export function taskCostActual(t: Task): number {
  if (t.cost_actual !== undefined) return t.cost_actual ?? 0;
  return Math.round(taskCostPlan(t) * ((t.progress_pct || 0) / 100));
}

export function taskResource(t: Task): { name: string; units: number } {
  if (t.resource_assignments) {
    return {
      name: t.resource_assignments.map((item) => item.name).join(", ") || "—",
      units: t.resource_assignments[0]?.intensity ?? 0,
    };
  }
  return {
    name: t.resource_name || t.section || "Общестрой",
    units: t.resource_units ?? 1,
  };
}

function sampleTriangular(min: number, mode: number, max: number): number {
  const u = Math.random();
  const fc = (mode - min) / (max - min || 1);
  if (u < fc) return min + Math.sqrt(u * (max - min) * (mode - min));
  return max - Math.sqrt((1 - u) * (max - min) * (max - mode));
}

interface CatalogBarProps {
  open: boolean;
  onToggleOpen: () => void;
  columns: Record<TableColumnKey, boolean>;
  onToggleColumn: (key: TableColumnKey) => void;
  panels: PanelState[];
  onTogglePanel: (key: PanelKey) => void;
  onChangePlacement: (key: PanelKey, placement: PanelPlacement) => void;
}

export function SpiderCatalogBar({
  open,
  onToggleOpen,
  columns,
  onToggleColumn,
  panels,
  onTogglePanel,
  onChangePlacement,
}: CatalogBarProps) {
  const activeCols = Object.values(columns).filter(Boolean).length;
  const activePanels = panels.filter((p) => p.enabled);

  return (
    <div className="spider-ribbon">
      <div className="spider-ribbon-top">
        <button
          type="button"
          className={`spider-ribbon-btn ${open ? "active" : ""}`}
          onClick={onToggleOpen}
        >
          <SlidersHorizontal size={15} />
          <span>Каталог визуализаций (Spider)</span>
          <span className="spider-badge">
            {activeCols + activePanels.length}
          </span>
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>

        <div className="spider-quick-chips">
          {activeCols > 0 && (
            <span className="spider-quick-chip col">
              <Columns3 size={12} /> Колонок в таблице: {activeCols}
            </span>
          )}
          {activePanels.map((p) => {
            const meta = PANEL_CATEGORIES.flatMap((c) => c.items).find(
              (i) => i.key === p.key,
            );
            if (!meta) return null;
            return (
              <span key={p.key} className="spider-quick-chip">
                {meta.label}
                <small>
                  {p.placement === "above"
                    ? "↑ над"
                    : p.placement === "floating"
                      ? "⤢ окно"
                      : "↓ под"}
                </small>
                <button
                  type="button"
                  title="Убрать"
                  onClick={() => onTogglePanel(p.key)}
                >
                  <X size={11} />
                </button>
              </span>
            );
          })}
          {activeCols === 0 && activePanels.length === 0 && (
            <span className="spider-ribbon-hint">
              Выберите колонки в таблицу или доп. окна (ресурсы, S-кривая,
              Монте-Карло, WBS)
            </span>
          )}
        </div>
      </div>

      {open && (
        <div className="spider-catalog-grid">
          <div className="spider-cat-card">
            <div className="spider-cat-title">
              <Columns3 size={14} /> Колонки таблицы Ганта
            </div>
            <div className="spider-cat-list">
              {TABLE_COLUMNS_CATALOG.map((col) => (
                <label key={col.key} className="spider-cat-item">
                  <input
                    type="checkbox"
                    checked={columns[col.key]}
                    onChange={() => onToggleColumn(col.key)}
                  />
                  <span>{col.label}</span>
                </label>
              ))}
            </div>
          </div>

          {PANEL_CATEGORIES.map((cat) => (
            <div key={cat.id} className="spider-cat-card">
              <div className="spider-cat-title">{cat.title}</div>
              <div className="spider-cat-list">
                {cat.items.map(({ key, label, hint, Icon }) => {
                  const st = panels.find((p) => p.key === key);
                  const isOn = !!st?.enabled;
                  return (
                    <div key={key} className="spider-cat-item-row">
                      <label className="spider-cat-item" title={hint}>
                        <input
                          type="checkbox"
                          checked={isOn}
                          onChange={() => onTogglePanel(key)}
                        />
                        <Icon size={14} />
                        <span>{label}</span>
                      </label>
                      {isOn && st && (
                        <select
                          aria-label={`Размещение ${label}`}
                          className="spider-place-select"
                          value={st.placement}
                          onChange={(e) =>
                            onChangePlacement(
                              key,
                              e.target.value as PanelPlacement,
                            )
                          }
                        >
                          <option value="above">Над Гантом</option>
                          <option value="below">Под Гантом</option>
                          <option value="floating">Свободное окно</option>
                        </select>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface ZoneProps {
  zone: PanelPlacement;
  projectName: string;
  projectStart: string;
  tasks: Task[];
  wbs?: WbsNode[];
  cpm?: CpmAnalysis;
  calendars?: ProjectCalendar[];
  financialScope?: { projectId: string; graphId: string | null; refresh?: unknown };
  panels: PanelState[];
  onTogglePanel: (key: PanelKey) => void;
  onMovePanel: (key: PanelKey, dir: "up" | "down") => void;
  onChangePlacement: (key: PanelKey, placement: PanelPlacement) => void;
  onDragFloating: (key: PanelKey, x: number, y: number) => void;
  onSelectTask?: (taskId: string) => void;
}

export function SpiderPanelsZone({
  zone,
  projectName,
  projectStart,
  tasks,
  wbs,
  cpm: evaluatedTiming,
  calendars,
  financialScope,
  panels,
  onTogglePanel,
  onMovePanel,
  onChangePlacement,
  onDragFloating,
  onSelectTask,
}: ZoneProps) {
  const ordered = useMemo(() => sorted(tasks), [tasks]);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [mcMetric, setMcMetric] = useState<"duration" | "cost">("duration");
  const [mcShowDensity, setMcShowDensity] = useState(true);
  const [mcShowCdf, setMcShowCdf] = useState(true);
  const [mcSeed, setMcSeed] = useState(1);
  const [mcTargetInput, setMcTargetInput] = useState("");
  const [mcShowFormula, setMcShowFormula] = useState(false);
  const [mcMeta, setMcMeta] = useState<{ at: string; reason: string }>(() => ({
    at: new Date().toLocaleTimeString("ru-RU"),
    reason: "первичный расчёт",
  }));
  const dragRef = useRef<{
    key: PanelKey;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const scheduleSignature = useMemo(
    () =>
      ordered
        .map(
          (t) =>
            `${t.id}:${t.start_date}:${t.duration_days}:${t.predecessor_ids.join(",")}:${taskCostPlan(t)}`,
        )
        .join("|"),
    [ordered],
  );

  const firstSigRef = useRef(true);
  useEffect(() => {
    if (firstSigRef.current) {
      firstSigRef.current = false;
      return;
    }
    setMcMeta({
      at: new Date().toLocaleTimeString("ru-RU"),
      reason: "изменение графика (работы / сдвиг / связи)",
    });
  }, [scheduleSignature]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setMcSeed((s) => s + 1);
      setMcMeta({
        at: new Date().toLocaleTimeString("ru-RU"),
        reason: "автообновление (1 раз в час)",
      });
    }, 3600 * 1000);
    return () => window.clearInterval(timer);
  }, []);

  const cpm = useMemo(() => {
    try {
      return analyze(ordered, evaluatedTiming);
    } catch {
      return null;
    }
  }, [ordered, evaluatedTiming]);

  const latestRef = useRef({ ordered, cpm });
  latestRef.current = { ordered, cpm };

  const mcDist = useMemo(() => {
    void scheduleSignature;
    void mcSeed;
    const { ordered: curOrdered, cpm: curCpm } = latestRef.current;
    const runs = 1000;
    const samples: number[] = [];
    const byId = new Map(curOrdered.map((t) => [t.id, t]));
    const order = curCpm?.order ?? curOrdered.map((t) => t.id);
    for (let r = 0; r < runs; r++) {
      if (mcMetric === "duration") {
        const finish = new Map<string, number>();
        order.forEach((id) => {
          const t = byId.get(id);
          if (!t) return;
          const dur = sampleTriangular(
            t.duration_days * 0.85,
            t.duration_days,
            t.duration_days * 1.35,
          );
          const st = Math.max(
            0,
            ...t.predecessor_ids.map((p) => finish.get(p) || 0),
          );
          finish.set(id, st + dur);
        });
        samples.push(Math.max(0, ...finish.values()));
      } else {
        let total = 0;
        curOrdered.forEach((t) => {
          const c = taskCostPlan(t);
          total += sampleTriangular(c * 0.9, c, c * 1.28);
        });
        samples.push(total);
      }
    }
    samples.sort((a, b) => a - b);
    const min = samples[0] ?? 0;
    const max = samples[samples.length - 1] ?? 1;
    const binsCount = 24;
    const step = Math.max(0.001, (max - min) / binsCount);
    const bins = Array.from({ length: binsCount }, () => ({ count: 0, cdf: 0 }));
    samples.forEach((v) => {
      bins[Math.min(binsCount - 1, Math.floor((v - min) / step))].count += 1;
    });
    let acc = 0;
    bins.forEach((b) => {
      acc += b.count;
      b.cdf = acc / runs;
    });
    return {
      runs,
      samples,
      bins,
      maxCount: Math.max(1, ...bins.map((b) => b.count)),
      min,
      max,
      p50: samples[Math.floor(runs * 0.5)] ?? 0,
      p80: samples[Math.floor(runs * 0.8)] ?? 0,
      p90: samples[Math.floor(runs * 0.9)] ?? 0,
    };
  }, [scheduleSignature, mcMetric, mcSeed]);

  const zonePanels = panels.filter((p) => p.enabled && p.placement === zone);
  if (zonePanels.length === 0) return null;

  const minDay = ordered.length
    ? Math.min(...ordered.map((t) => day(t.start_date)))
    : day(projectStart);
  const maxDay = ordered.length
    ? Math.max(...ordered.map((t) => day(t.end_date)))
    : minDay;
  const span = Math.max(1, maxDay - minDay + 1);
  const bounds = { minDay, maxDay, span };

  const groups = new Map<string, Task[]>();
  ordered.forEach((t) => {
    const sec = t.section || "Без раздела";
    if (!groups.has(sec)) groups.set(sec, []);
    groups.get(sec)!.push(t);
  });
  function summarizePhase(name: string, items: Task[]) {
    const start = Math.min(...items.map((i) => day(i.start_date)));
    const end = Math.max(...items.map((i) => day(i.end_date)));
    const costPlan = items.reduce((s, i) => s + taskCostPlan(i), 0);
    const costActual = items.reduce((s, i) => s + taskCostActual(i), 0);
    const avgProgress =
      costPlan > 0
        ? Math.round(
            items.reduce(
              (s, i) => s + ((i.progress_pct || 0) * taskCostPlan(i)) / 100,
              0,
            ) /
              (costPlan / 100),
          )
        : 0;
    const workDays = items.reduce((s, i) => s + i.duration_days, 0);
    return {
      name,
      items,
      startDate: iso(start),
      endDate: iso(end),
      durationDays: end - start + 1,
      workDays,
      costPlan,
      costActual,
      priced: items.filter((item) => item.cost_plan !== null).length,
      progress: avgProgress,
    };
  }
  const phases = Array.from(groups, ([name, items]) => summarizePhase(name, items));
  const outline = activeWbsRows(wbs ?? []);
  const assigned = wbsForecast(outline, ordered).groups;
  const wbsPhases = outline.length ? [
    ...outline.map(({ node, code }) => ({ name: `${code} · ${node.name}`, items: assigned.get(node.id) ?? [] })),
    { name: "Работы без элемента ИСР", items: assigned.get(null) ?? [] },
  ].filter(({ items }) => items.length).map(({ name, items }) => summarizePhase(name, items)) : phases;

  const projectSummary = {
    startDate: iso(bounds.minDay),
    endDate: iso(bounds.maxDay),
    durationDays: bounds.span,
    workDays: ordered.reduce((s, t) => s + t.duration_days, 0),
    costPlan: phases.reduce((s, p) => s + p.costPlan, 0),
    priced: phases.reduce((s, p) => s + p.priced, 0),
    costActual: phases.reduce((s, p) => s + p.costActual, 0),
    ev: ordered.reduce(
      (s, t) => s + taskCostPlan(t) * ((t.progress_pct || 0) / 100),
      0,
    ),
    progress: 0,
  };
  projectSummary.progress =
    projectSummary.costPlan > 0
      ? Math.round((projectSummary.ev / projectSummary.costPlan) * 100)
      : 0;
  function labeledCost(cost: number, priced: number, count: number) {
    if (!priced) return "—";
    return fmtMoney(cost) + (priced === count ? "" : ` · ${priced}/${count} работ`);
  }

  const renderBody = (key: PanelKey) => {
    if (key === "wbsTable") {
      return (
        <div className="spider-table-scroll">
          <table className="spider-wbs-table">
            <thead>
              <tr>
                <th>№</th>
                <th>Название / Фаза</th>
                <th>Начало</th>
                <th>Окончание</th>
                <th>Дни</th>
                <th>Часы</th>
                <th>Стоимость [План]</th>
                <th>Объём [План]</th>
                <th>Объём [Факт]</th>
                <th>Резерв</th>
                <th>Гант (План / Факт)</th>
              </tr>
            </thead>
            <tbody>
              <tr className="row-project">
                <td>0</td>
                <td>
                  <strong>{projectName}</strong>
                </td>
                <td>{dateLabel(projectSummary.startDate)}</td>
                <td>{dateLabel(projectSummary.endDate)}</td>
                <td>{projectSummary.durationDays}</td>
                <td>{projectSummary.workDays * 8}</td>
                <td>{labeledCost(projectSummary.costPlan, projectSummary.priced, ordered.length)}</td>
                <td>—</td>
                <td>—</td>
                <td>0</td>
                <td>
                  <div className="mini-gantt-track">
                    <div
                      className="mini-gantt-bar project"
                      style={{ left: "0%", width: "100%" }}
                    >
                      <span
                        className="mini-gantt-prog"
                        style={{ width: `${projectSummary.progress}%` }}
                      />
                    </div>
                  </div>
                </td>
              </tr>
              {wbsPhases.map((phase, pIdx) => {
                const isCollapsed = !!collapsed[phase.name];
                const leftPct =
                  ((day(phase.startDate) - bounds.minDay) / bounds.span) * 100;
                const widthPct = (phase.durationDays / bounds.span) * 100;
                return (
                  <Fragment key={`phase-${phase.name}`}>
                    <tr
                      className="row-phase"
                      onClick={() =>
                        setCollapsed((prev) => ({
                          ...prev,
                          [phase.name]: !prev[phase.name],
                        }))
                      }
                    >
                      <td>{pIdx + 1}</td>
                      <td>
                        <span className="phase-toggle">
                          {isCollapsed ? (
                            <ChevronRight size={14} />
                          ) : (
                            <ChevronDown size={14} />
                          )}
                          <i
                            className="phase-dot"
                            style={{ background: phaseColor(phase.name) }}
                          />
                          <strong>{phase.name}</strong>
                          <small>({phase.items.length})</small>
                        </span>
                      </td>
                      <td>{dateLabel(phase.startDate)}</td>
                      <td>{dateLabel(phase.endDate)}</td>
                      <td>{phase.durationDays}</td>
                      <td>{phase.workDays * 8}</td>
                      <td>{labeledCost(phase.costPlan, phase.priced, phase.items.length)}</td>
                      <td>—</td>
                      <td>—</td>
                      <td>—</td>
                      <td>
                        <div className="mini-gantt-track">
                          <div
                            className="mini-gantt-bar phase"
                            style={{
                              left: `${leftPct}%`,
                              width: `${Math.max(2, widthPct)}%`,
                              background: phaseColor(phase.name),
                            }}
                          >
                            <span
                              className="mini-gantt-prog"
                              style={{ width: `${phase.progress}%` }}
                            />
                          </div>
                        </div>
                      </td>
                    </tr>
                    {!isCollapsed &&
                      phase.items.map((t) => {
                        const tLeft =
                          ((day(t.start_date) - bounds.minDay) / bounds.span) *
                          100;
                        const tWidth = ((day(t.end_date) - day(t.start_date) + 1) / bounds.span) * 100;
                        const isCrit = cpm?.critical.has(t.id);
                        const fl = cpm?.totalFloat.get(t.id) ?? 0;
                        return (
                          <tr
                            key={t.id}
                            className="row-task"
                            onClick={() => onSelectTask?.(t.id)}
                          >
                            <td>{t.code}</td>
                            <td className="task-indent">
                              {t.title}
                              {isCrit && <span className="crit-pill">КП</span>}
                            </td>
                            <td>{dateLabel(t.start_date)}</td>
                            <td>{dateLabel(t.end_date)}</td>
                            <td>{t.duration_days}</td>
                            <td>{t.duration_days * 8}</td>
                            <td>{t.cost_plan === null ? "—" : fmtMoney(taskCostPlan(t))}</td>
                            <td>
                              {t.volume.toLocaleString("ru-RU")} {t.unit}
                            </td>
                            <td>
                              {t.actual_volume.toLocaleString("ru-RU")} {t.unit}{" "}
                              ({t.progress_pct}%)
                            </td>
                            <td>{fl} дн.</td>
                            <td>
                              <div className="mini-gantt-track">
                                <div
                                  className={`mini-gantt-bar ${isCrit ? "crit" : ""}`}
                                  style={{
                                    left: `${tLeft}%`,
                                    width: `${Math.max(2, tWidth)}%`,
                                  }}
                                >
                                  <span
                                    className="mini-gantt-prog"
                                    style={{
                                      width: `${Math.min(100, t.progress_pct || 0)}%`,
                                    }}
                                  />
                                </div>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      );
    }

    if (key === "wbsTree") {
      return (
        <div className="wbs-tree">
          <div className="wbs-root-card">
            <div className="wbs-card-title">{projectName}</div>
            <div className="wbs-card-meta">
              {dateLabel(projectSummary.startDate)} –{" "}
              {dateLabel(projectSummary.endDate)} · {projectSummary.durationDays}{" "}
              дн. · {labeledCost(projectSummary.costPlan, projectSummary.priced, ordered.length)} · Готовность:{" "}
              {projectSummary.progress}%
            </div>
          </div>
          <div className="wbs-phases-grid">
            {wbsPhases.map((phase) => (
              <div
                key={phase.name}
                className="wbs-phase-col"
                style={{ borderTopColor: phaseColor(phase.name) }}
              >
                <div className="wbs-phase-card">
                  <div className="wbs-card-title">{phase.name}</div>
                  <div className="wbs-card-meta">
                    {dateLabel(phase.startDate)} – {dateLabel(phase.endDate)} ·{" "}
                    {phase.durationDays} дн.
                  </div>
                  <div className="wbs-card-meta">
                    {labeledCost(phase.costPlan, phase.priced, phase.items.length)} · {phase.progress}%
                  </div>
                </div>
                <div className="wbs-tasks-stack">
                  {phase.items.map((t) => (
                    <button
                      type="button"
                      key={t.id}
                      className="wbs-task-card"
                      onClick={() => onSelectTask?.(t.id)}
                    >
                      <div className="wbs-task-head">
                        <span>#{t.code}</span>
                        <span>{t.progress_pct}%</span>
                      </div>
                      <div className="wbs-task-name">{t.title}</div>
                      <div className="wbs-task-foot">
                        {dateLabel(t.start_date)}–{dateLabel(t.end_date)} ·{" "}
                        {t.duration_days} дн.
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      );
    }

    if (key === "phaseNetwork") {
      return (
        <div className="phase-net-grid">
          {phases.map((phase) => (
            <div
              key={phase.name}
              className="phase-net-box"
              style={{ borderColor: phaseColor(phase.name) }}
            >
              <div
                className="phase-net-title"
                style={{ background: phaseColor(phase.name) }}
              >
                <span>{phase.name}</span>
                <span>{phase.progress}%</span>
              </div>
              <div className="phase-net-nodes">
                {phase.items.map((t) => {
                  const isCrit = cpm?.critical.has(t.id);
                  const preds = t.predecessor_ids
                    .map((pid) => ordered.find((x) => x.id === pid)?.code)
                    .filter(Boolean);
                  return (
                    <button
                      type="button"
                      key={t.id}
                      className={`phase-net-node ${isCrit ? "crit" : ""}`}
                      onClick={() => onSelectTask?.(t.id)}
                    >
                      <div className="node-top">
                        <b>{t.code}</b>
                        <span>{t.duration_days} дн.</span>
                      </div>
                      <div className="node-title">{t.title}</div>
                      <div className="node-bottom">
                        <span>
                          {preds.length ? `После: ${preds.join(", ")}` : "Старт"}
                        </span>
                        <span>{t.progress_pct}%</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      );
    }

    if (key === "resources") {
      const byRes = new Map<string, number[]>();
      const persisted = ordered.some((task) => task.resource_assignments !== undefined);
      if (!persisted) ordered.forEach((t) => {
        const { name, units } = taskResource(t);
        if (!byRes.has(name)) byRes.set(name, Array(bounds.span).fill(0));
        const arr = byRes.get(name)!;
        const sIdx = Math.max(0, day(t.start_date) - bounds.minDay);
        const eIdx = Math.min(bounds.span - 1, day(t.end_date) - bounds.minDay);
        for (let i = sIdx; i <= eIdx; i++) arr[i] += units;
      });
      const input = persisted ? resourceLoad(ordered, calendars ?? [], bounds.minDay, bounds.span)
        : Array.from(byRes, ([name, daily]) => ({ key: name, name, daily, unit: "", limit: () => 1 }));
      const resourceRows = input.map((row) => {
        const limits = row.daily.map((_, idx) => row.limit(bounds.minDay + idx));
        const overload = row.daily.map((value, idx) => {
          const limit = limits[idx];
          return limit !== null && value > limit + 0.0001;
        });
        return { ...row, max: row.daily.reduce((peak, value) => Math.max(peak, value), 0),
          limits, overload, hasOverload: overload.some(Boolean) };
      });
      return (
        <div className="res-list">
          {!resourceRows.length && <p className="ksg-empty">В графике нет назначений ресурсов.</p>}
          {resourceRows.map((res) => (
            <div key={res.key} className="res-row">
              <div className="res-label">
                <strong>{res.name}</strong>
                <span>
                  Пик: {res.max.toFixed(2)} {res.unit}{" "}
                  {res.hasOverload && <em className="overload-tag">Перегруз</em>}
                </span>
              </div>
              <div className="res-bars">
                {res.daily.map((val, idx) => {
                  const h = Math.min(100, (val / Math.max(1, res.max)) * 100);
                  const overload = res.overload[idx];
                  const limit = res.limits[idx];
                  return (
                    <div
                      key={idx}
                      className="res-bar-cell"
                      title={`${dateLabel(iso(bounds.minDay + idx))}: ${val.toFixed(2)} ${res.unit}${limit === null ? "" : ` из ${limit.toFixed(2)}`}`}
                    >
                      <div
                        className={`res-bar-fill ${overload ? "over" : val > 0 ? "busy" : ""}`}
                        style={{ height: `${val > 0 ? Math.max(18, h) : 0}%` }}
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      );
    }

    if (key === "scurve") {
      if (financialScope) {
        return <FinancialAnalysis key={`${financialScope.projectId}:${financialScope.graphId ?? ""}`} {...financialScope} compact />;
      }
      const days: { pv: number; ev: number; ac: number }[] = [];
      let cumPv = 0;
      let cumEv = 0;
      let cumAc = 0;
      for (let i = 0; i < bounds.span; i++) {
        const d = bounds.minDay + i;
        let dayPv = 0;
        let dayEv = 0;
        let dayAc = 0;
        ordered.forEach((t) => {
          const s = day(t.start_date);
          const e = day(t.end_date);
          if (d >= s && d <= e) {
            const perDayPlan = taskCostPlan(t) / Math.max(1, t.duration_days);
            dayPv += perDayPlan;
            const prog = (t.progress_pct || 0) / 100;
            if (d - s < t.duration_days * prog) {
              dayEv += perDayPlan;
              const actualRatio =
                taskCostPlan(t) > 0
                  ? taskCostActual(t) / (taskCostPlan(t) * Math.max(0.01, prog))
                  : 1;
              dayAc += perDayPlan * actualRatio;
            }
          }
        });
        cumPv += dayPv;
        cumEv += dayEv;
        cumAc += dayAc;
        days.push({ pv: cumPv, ev: cumEv, ac: cumAc });
      }
      const maxVal = Math.max(
        1,
        ...days.map((d) => Math.max(d.pv, d.ev, d.ac)),
      );
      const n = Math.max(1, days.length - 1);
      const toPts = (pick: (d: (typeof days)[0]) => number) =>
        days
          .map((d, i) => {
            const x = 60 + (i / n) * 680;
            const y = 190 - (pick(d) / maxVal) * 165;
            return `${x.toFixed(1)},${y.toFixed(1)}`;
          })
          .join(" ");
      return (
        <>
          <div className="evm-kpis">
            <span>План (PV): {fmtMoney(projectSummary.costPlan)}</span>
            <span>Освоено (EV): {fmtMoney(projectSummary.ev)}</span>
            <span>Факт (AC): {fmtMoney(projectSummary.costActual)}</span>
          </div>
          <div className="scurve-box">
            <svg viewBox="0 0 760 220" className="scurve-svg">
              {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
                const y = 190 - frac * 165;
                return (
                  <g key={frac}>
                    <line
                      x1="60"
                      y1={y}
                      x2="740"
                      y2={y}
                      stroke="#e2e8f0"
                      strokeDasharray="3 3"
                    />
                    <text
                      x="54"
                      y={y + 4}
                      textAnchor="end"
                      fontSize="10"
                      fill="#64748b"
                    >
                      {Math.round((maxVal * frac) / 1000)}к
                    </text>
                  </g>
                );
              })}
              <polyline
                fill="none"
                stroke="#2563eb"
                strokeWidth="2.5"
                points={toPts((d) => d.pv)}
              />
              <polyline
                fill="none"
                stroke="#16a34a"
                strokeWidth="2.5"
                points={toPts((d) => d.ev)}
              />
              <polyline
                fill="none"
                stroke="#dc2626"
                strokeWidth="2"
                strokeDasharray="5 3"
                points={toPts((d) => d.ac)}
              />
              <text x="60" y="210" fontSize="10" fill="#64748b">
                {dateLabel(projectSummary.startDate)}
              </text>
              <text
                x="740"
                y="210"
                textAnchor="end"
                fontSize="10"
                fill="#64748b"
              >
                {dateLabel(projectSummary.endDate)}
              </text>
            </svg>
            <div className="scurve-legend">
              <span>
                <i style={{ background: "#2563eb" }} /> План (PV)
              </span>
              <span>
                <i style={{ background: "#16a34a" }} /> Освоено (EV)
              </span>
              <span>
                <i style={{ background: "#dc2626" }} /> Факт. затраты (AC)
              </span>
            </div>
          </div>
        </>
      );
    }

    if (mcMetric === "cost" && projectSummary.priced < ordered.length) {
      return <div className="ksg-empty">
        <p>Для прогноза стоимости нужны ставки по всем работам.</p>
        <button className="ksg-button" onClick={() => { setMcMetric("duration"); setMcTargetInput(""); }}>Прогноз длительности</button>
      </div>;
    }

    // montecarlo (использует стабильный кэш mcDist)
    const { runs, samples, bins, maxCount, min, max, p50, p80, p90 } = mcDist;
    const baseVal =
      mcMetric === "duration" ? bounds.span : projectSummary.costPlan;
    const parsedTarget = Number(mcTargetInput.replace(/\s+/g, ""));
    const target =
      mcTargetInput.trim() && Number.isFinite(parsedTarget) && parsedTarget > 0
        ? parsedTarget
        : baseVal;
    const probUnderTarget =
      (samples.filter((s) => s <= target).length / runs) * 100;

    return (
      <>
        <div className="mc-controls">
          <label>
            Показатель:
            <select
              value={mcMetric}
              onChange={(e) => {
                setMcMetric(e.target.value as "duration" | "cost");
                setMcTargetInput("");
              }}
            >
              <option value="duration">Длительность (дни)</option>
              <option value="cost" disabled={projectSummary.priced < ordered.length}>Общая стоимость (руб.)</option>
            </select>
          </label>
          <label>
            Цель:
            <input
              type="text"
              placeholder={
                mcMetric === "duration"
                  ? String(bounds.span)
                  : String(Math.round(projectSummary.costPlan))
              }
              value={mcTargetInput}
              onChange={(e) => setMcTargetInput(e.target.value)}
            />
          </label>
          <label className="mc-check">
            <input
              type="checkbox"
              checked={mcShowDensity}
              onChange={(e) => setMcShowDensity(e.target.checked)}
            />
            Плотность
          </label>
          <label className="mc-check">
            <input
              type="checkbox"
              checked={mcShowCdf}
              onChange={(e) => setMcShowCdf(e.target.checked)}
            />
            Распределение
          </label>
          <button
            type="button"
            className="ksg-button secondary compact"
            onClick={() => {
              setMcSeed((s) => s + 1);
              setMcMeta({
                at: new Date().toLocaleTimeString("ru-RU"),
                reason: "принудительно",
              });
            }}
          >
            <RefreshCw size={13} /> Пересчитать
          </button>
          <button
            type="button"
            className="ksg-button secondary compact"
            onClick={() => setMcShowFormula((v) => !v)}
          >
            <HelpCircle size={13} /> {mcShowFormula ? "Скрыть расчёт" : "Как считается"}
          </button>
        </div>
        <div className="mc-status">
          Обновлено в <b>{mcMeta.at}</b> ({mcMeta.reason}) · Пересчёт: 1 раз/час, при добавлении/сдвиге работ, изменении связей или вручную
        </div>
        {mcShowFormula && (
          <div className="mc-formula-box">
            <b>Методика расчёта (1 000 прогонов Монте-Карло):</b>
            <ul>
              <li>
                <b>По длительности:</b> в каждом прогоне для каждой работы моделируется случайная длительность по треугольному распределению (оптимистично <code>0.85 × дн.</code>, базово <code>1.00 × дн.</code>, пессимистично <code>1.35 × дн.</code>), затем прогоняется критический путь (CPM) по всем связям <code>predecessor_ids</code> и берётся итоговый срок проекта.
              </li>
              <li>
                <b>По стоимости:</b> в каждом прогоне стоимость каждой работы берётся по треугольному распределению (<code>0.90 × План</code> — <code>1.00 × План</code> — <code>1.28 × План</code>) и суммируется по всем работам.
              </li>
              <li>
                <b>Метрики:</b> отсортированные 1 000 исходов дают <code>P50</code>, <code>P80</code>, <code>P90</code> и вероятность <code>(кол-во прогонов ≤ Цель) / 1000 × 100%</code>.
              </li>
            </ul>
          </div>
        )}
        <div className="mc-kpis">
          <span>
            Вероятность ≤{" "}
            <b>
              {mcMetric === "duration"
                ? `${Math.round(target)} дн.`
                : fmtMoney(target)}
            </b>
            : <strong>{probUnderTarget.toFixed(1)}%</strong>
          </span>
          <span>
            P50:{" "}
            {mcMetric === "duration" ? `${p50.toFixed(1)} дн.` : fmtMoney(p50)}
          </span>
          <span>
            P80:{" "}
            {mcMetric === "duration" ? `${p80.toFixed(1)} дн.` : fmtMoney(p80)}
          </span>
          <span>
            P90:{" "}
            {mcMetric === "duration" ? `${p90.toFixed(1)} дн.` : fmtMoney(p90)}
          </span>
        </div>
        <div className="scurve-box">
          <svg viewBox="0 0 760 230" className="scurve-svg">
            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const y = 195 - frac * 170;
              return (
                <g key={frac}>
                  <line
                    x1="50"
                    y1={y}
                    x2="730"
                    y2={y}
                    stroke="#e2e8f0"
                    strokeDasharray="3 3"
                  />
                  <text
                    x="44"
                    y={y + 4}
                    textAnchor="end"
                    fontSize="10"
                    fill="#64748b"
                  >
                    {Math.round(frac * 100)}%
                  </text>
                </g>
              );
            })}
            {mcShowDensity &&
              bins.map((b, i) => {
                const barW = 680 / bins.length - 2;
                const x = 50 + i * (680 / bins.length) + 1;
                const h = (b.count / maxCount) * 170;
                return (
                  <rect
                    key={i}
                    x={x}
                    y={195 - h}
                    width={Math.max(4, barW)}
                    height={h}
                    fill="#cbd5e1"
                    stroke="#94a3b8"
                  />
                );
              })}
            {mcShowCdf && (
              <polyline
                fill="none"
                stroke="#0f172a"
                strokeWidth="2.5"
                points={bins
                  .map((b, i) => {
                    const x = 50 + (i + 0.5) * (680 / bins.length);
                    const y = 195 - b.cdf * 170;
                    return `${x.toFixed(1)},${y.toFixed(1)}`;
                  })
                  .join(" ")}
              />
            )}
            {(() => {
              const ratio = Math.max(
                0,
                Math.min(1, (target - min) / Math.max(0.001, max - min)),
              );
              const tx = 50 + ratio * 680;
              return (
                <line
                  x1={tx}
                  y1="20"
                  x2={tx}
                  y2="195"
                  stroke="#dc2626"
                  strokeWidth="2"
                />
              );
            })()}
            <text x="50" y="216" fontSize="10" fill="#64748b">
              {mcMetric === "duration" ? `${min.toFixed(1)} дн.` : fmtMoney(min)}
            </text>
            <text x="730" y="216" textAnchor="end" fontSize="10" fill="#64748b">
              {mcMetric === "duration" ? `${max.toFixed(1)} дн.` : fmtMoney(max)}
            </text>
          </svg>
        </div>
      </>
    );
  };

  return (
    <div className={zone === "floating" ? "spider-floating-layer" : "spider-zone"}>
      {zonePanels.map((panel) => {
        const meta = PANEL_CATEGORIES.flatMap((c) => c.items).find(
          (i) => i.key === panel.key,
        );
        if (!meta) return null;
        const { label, Icon } = meta;
        const isFloat = zone === "floating";

        return (
          <section
            key={panel.key}
            className={`spider-panel ${isFloat ? "floating" : ""}`}
            style={
              isFloat
                ? { left: panel.x, top: panel.y }
                : undefined
            }
          >
            <div
              className={`spider-panel-head ${isFloat ? "draggable" : ""}`}
              onMouseDown={
                isFloat
                  ? (e) => {
                      if ((e.target as HTMLElement).closest("button")) return;
                      dragRef.current = {
                        key: panel.key,
                        startX: e.clientX,
                        startY: e.clientY,
                        origX: panel.x,
                        origY: panel.y,
                      };
                      const onMove = (ev: MouseEvent) => {
                        if (!dragRef.current) return;
                        onDragFloating(
                          dragRef.current.key,
                          Math.max(12, dragRef.current.origX + ev.clientX - dragRef.current.startX),
                          Math.max(60, dragRef.current.origY + ev.clientY - dragRef.current.startY),
                        );
                      };
                      const onUp = () => {
                        dragRef.current = null;
                        window.removeEventListener("mousemove", onMove);
                        window.removeEventListener("mouseup", onUp);
                      };
                      window.addEventListener("mousemove", onMove);
                      window.addEventListener("mouseup", onUp);
                    }
                  : undefined
              }
            >
              <h3>
                <Icon size={16} /> {label}
              </h3>
              <div className="spider-win-actions">
                {!isFloat && (
                  <>
                    <button
                      type="button"
                      className="ksg-icon"
                      title="Переместить вверх"
                      onClick={() => onMovePanel(panel.key, "up")}
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      type="button"
                      className="ksg-icon"
                      title="Переместить вниз"
                      onClick={() => onMovePanel(panel.key, "down")}
                    >
                      <ArrowDown size={14} />
                    </button>
                  </>
                )}
                <button
                  type="button"
                  className="ksg-icon"
                  title={
                    isFloat
                      ? "Закрепить под Гантом"
                      : "Открепить в свободное окно"
                  }
                  onClick={() =>
                    onChangePlacement(
                      panel.key,
                      isFloat ? "below" : "floating",
                    )
                  }
                >
                  {isFloat ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
                </button>
                <button
                  type="button"
                  className="ksg-icon"
                  title="Закрыть панель"
                  onClick={() => onTogglePanel(panel.key)}
                >
                  <X size={14} />
                </button>
              </div>
            </div>
            <div className="spider-panel-body">{renderBody(panel.key)}</div>
          </section>
        );
      })}
    </div>
  );
}

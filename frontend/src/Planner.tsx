import { useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Bell,
  CalendarDays,
  Check,
  ChevronDown,
  Download,
  GitBranch,
  GripVertical,
  History,
  Layers,
  Link2,
  LogOut,
  Map as MapIcon,
  Percent,
  Play,
  Plug,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Square,
  TriangleAlert,
  X,
} from "lucide-react";
import { api } from "./api";
import { Recorder } from "./recorder";
import {
  fmtMoneyShort,
  initialPanelsState,
  PanelKey,
  PanelPlacement,
  PanelState,
  SpiderCatalogBar,
  SpiderPanelsZone,
  TABLE_COLUMNS_CATALOG,
  TableColumnKey,
  taskCostPlan,
  taskResource,
} from "./SpiderDetails";
import {
  Alert,
  analyze,
  dateLabel,
  day,
  iso,
  ProjectModule,
  Schedule,
  shift,
  sorted,
  Task,
} from "./schedule";

type Obj = Record<string, any>;
const names: Record<string, string> = {
  "ui.click": "Нажатие",
  "field.focus": "Выбор поля",
  "field.commit": "Изменение поля",
  "selection.change": "Выбор работы",
  "filter.change": "Поиск работ",
  "view.change": "Смена представления",
  "zoom.change": "Масштаб календаря",
  scroll: "Прокрутка",
  gesture: "Перетаскивание",
  "action.requested": "Начало действия",
  "action.succeeded": "Действие выполнено",
  "action.failed": "Ошибка действия",
  "task.create": "Создание работы",
  "task.update": "Изменение работы",
  "task.archive": "Удаление из графика",
  "schedule.recalculate": "Расчёт по связям",
  "session.resume": "Открытие сессии",
  "page.leave": "Выход из представления",
  "page.hidden": "Вкладка скрыта",
  "page.visible": "Возврат во вкладку",
  "export.requested": "Выгрузка записи",
  "dependency.edit": "Изменение связей",
};
const nowDate = () => new Date().toLocaleDateString("sv-SE");
const EMPTY_STATUS = {
  ready: false,
  pending: 0,
  sent: 0,
  error: "",
  session: "",
  mode: "human",
};
const inputTask = (t: Task) => ({
  code: t.code,
  title: t.title,
  start_date: t.start_date,
  duration_days: t.duration_days,
  predecessor_ids: t.predecessor_ids,
  version: t.version,
});

export default function Planner() {
  const [user, setUser] = useState<Obj | null>(null),
    [projects, setProjects] = useState<Obj[]>([]),
    [pid, setPid] = useState(""),
    [plan, setPlan] = useState<Schedule | null>(null);
  const [login, setLogin] = useState({
      email: "planner@demo.local",
      password: "",
    }),
    [boot, setBoot] = useState(true),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [view, setView] = useState("gantt"),
    [query, setQuery] = useState(""),
    [scale, setScale] = useState(44),
    [criticalOn, setCriticalOn] = useState(true),
    [pan, setPan] = useState<number | null>(null);
  const [selected, setSelected] = useState(""),
    [editor, setEditor] = useState<Obj | null>(null),
    [popup, setPopup] = useState<Obj | null>(null),
    [preview, setPreview] = useState<Obj | null>(null),
    [undo, setUndo] = useState<Task | null>(null);
  const [recordStatus, setRecordStatus] = useState(EMPTY_STATUS),
    [sessions, setSessions] = useState<Obj[]>([]),
    [traceId, setTraceId] = useState(""),
    [events, setEvents] = useState<Obj[]>([]),
    [eventCount, setEventCount] = useState(0),
    [detail, setDetail] = useState<Obj | null>(null);
  const [snapshots, setSnapshots] = useState<Obj[]>([]),
    [activeSnap, setActiveSnap] = useState<Obj | null>(null),
    [playing, setPlaying] = useState(false),
    [mapGranularity, setMapGranularity] = useState<"50m" | "100m" | "zones">("50m"),
    [selectedSegIdx, setSelectedSegIdx] = useState<number>(0);
  const [catalogOpen, setCatalogOpen] = useState(false),
    [extraCols, setExtraCols] = useState<Record<TableColumnKey, boolean>>({
      cost: false,
      volume: false,
      hours: false,
      float: false,
      resource: false,
    }),
    [spiderPanels, setSpiderPanels] = useState<PanelState[]>(initialPanelsState),
    [ganttHeight, setGanttHeight] = useState<number>(560);
  const recorder = useRef<Recorder | null>(null),
    live = useRef<Obj>({}),
    grid = useRef<HTMLDivElement | null>(null),
    drag = useRef<Obj | null>(null),
    lastDrag = useRef(0),
    scrollTimer = useRef<ReturnType<typeof setTimeout>>(),
    searchTimer = useRef<ReturnType<typeof setTimeout>>(),
    playRef = useRef<ReturnType<typeof setInterval>>(),
    busyRef = useRef(false);
  busyRef.current = busy;
  const tasks = sorted(plan?.tasks || []),
    byId = new Map(tasks.map((t) => [t.id, t]));
  const metrics = analyze(tasks),
    visible = tasks.filter((t) =>
      (t.code + " " + t.title)
        .toLocaleLowerCase()
        .includes(query.toLocaleLowerCase()),
    );
  const editable = !!plan?.editable;
  const serverCapabilities = (plan as (Schedule & { capabilities?: Record<string, boolean> }) | null)?.capabilities;
  const persistedSchedule = serverCapabilities?.accepted_progress === true;
  const alertMeta = (plan as (Schedule & { alerts_meta?: { evaluated_on: string; timezone: string; delay_threshold_pp: number; mode: string } }) | null)?.alerts_meta;
  const detailsEditable = serverCapabilities?.task_details_edit === true;
  const axes = (plan as (Schedule & { axes?: { id: string; name: string; path: string; start_m: number; end_m: number }[] }) | null)?.axes ?? [];
  const minimum = tasks.length
    ? Math.min(...tasks.map((t) => day(t.start_date)))
    : day(plan?.project.start_date || nowDate());
  const maximum = tasks.length
    ? Math.max(...tasks.map((t) => day(t.end_date)))
    : minimum + 20;
  const start = pan ?? minimum,
    days = Math.max(24, Math.min(730, maximum - start + 8)),
    width = days * scale,
    activeExtraCols = TABLE_COLUMNS_CATALOG.filter((c) => extraCols[c.key]),
    extraWidth = activeExtraCols.reduce((s, c) => s + c.width, 0),
    leftWidth = 530 + extraWidth,
    gridCols = [
      "30px",
      "46px",
      "minmax(0, 1fr)",
      "45px",
      "95px",
      "40px",
      ...activeExtraCols.map((c) => `${c.width}px`),
    ].join(" "),
    rowHeight = 54;
  const duration = tasks.length ? maximum - minimum + 1 : 0,
    today = day(nowDate());
  const record = (
    kind: string,
    payload: Obj = {},
    action: string | null = null,
    result: Obj = {},
  ) => recorder.current?.record(kind, payload, action, result);
  live.current = {
    project_id: pid,
    view,
    zoom: scale,
    query,
    selected_task_id: selected,
    critical_path_visible: criticalOn,
    calendar_start: iso(start),
    viewport: { width: window.innerWidth, height: window.innerHeight },
    scroll: {
      left: grid.current?.scrollLeft || 0,
      top: grid.current?.scrollTop || 0,
    },
    visible_tasks: visible
      .slice(0, 80)
      .map((t) => ({
        id: t.id,
        code: t.code,
        start: t.start_date,
        end: t.end_date,
        duration: t.duration_days,
        predecessors: t.predecessor_ids,
        version: t.version,
      })),
    visible_task_count: visible.length,
  };
  function applyPlan(value: Schedule) {
    setPlan(value);
    live.current = {
      ...live.current,
      visible_tasks: value.tasks.slice(0, 80),
      visible_task_count: value.tasks.length,
    };
  }
  async function bootstrap() {
    try {
      const me = await api("/auth/me");
      setUser(me);
      const p = (await api("/projects")).filter((project: Obj) => project.code !== "KSG-DEMO");
      setProjects(p);
      setPid((current) =>
        p.some((x: Obj) => x.id === current)
          ? current
          : p.find((x: Obj) => x.code === "KSG-CONSTRUCTION")?.id || p[0]?.id || "",
      );
    } catch {
      setUser(null);
    } finally {
      setBoot(false);
    }
  }
  useEffect(() => {
    void bootstrap();
  }, []);
  useEffect(() => {
    if (!pid || !user) return;
    let active = true;
    setPlan(null);
    setSelected("");
    setEditor(null);
    setUndo(null);
    setPan(null);
    setQuery("");
    setError("");
    setRecordStatus(EMPTY_STATUS);
    api(`/projects/${pid}/schedule`)
      .then((data) => {
        if (active) applyPlan(data);
      })
      .catch((e) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [pid, user?.id]);
  useEffect(() => {
    if (!pid || !user || !plan || plan.project_id !== pid) return;
    let active = true;
    const rec = new Recorder(
      pid,
      user.id,
      () =>
        live.current.project_id === pid
          ? live.current
          : { project_id: pid, view: "project.leave" },
      (status) => {
        if (active) setRecordStatus(status);
      },
    );
    recorder.current = rec;
    void rec.start();
    const visibility = () =>
      void rec
        .record(document.hidden ? "page.hidden" : "page.visible")
        .then(() => rec.flush());
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", visibility);
      void rec.stop();
      if (recorder.current === rec) recorder.current = null;
    };
  }, [pid, user?.id, plan?.project_id]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timer);
  }, [notice]);
  async function loadSnapshots() {
    if (!pid) return;
    try {
      const data = await api(`/projects/${pid}/playback/snapshots`);
      setSnapshots(data);
    } catch {}
  }
  useEffect(() => {
    if (view === "playback" && pid && user) void loadSnapshots();
  }, [view, pid, user?.id]);
  useEffect(() => () => clearInterval(playRef.current), []);
  useEffect(() => {
    const node = document.querySelector<HTMLElement>('[data-editor="true"]');
    if (!node) return;
    const focus = node.querySelector<HTMLElement>(
      'input[name="title"], input, select',
    );
    focus?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busyRef.current) {
        setPopup(null);
        setEditor(null);
        setDetail(null);
      }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [!!editor, !!popup, !!detail]);
  async function mutate(
    kind: string,
    path: string,
    method: string,
    body: Obj,
    old?: Task,
  ) {
    if (!recorder.current?.ready) {
      setError("Дождитесь подключения чёрного ящика перед изменением графика.");
      return;
    }
    const action = crypto.randomUUID();
    setBusy(true);
    setError("");
    await record("action.requested", { kind, ...body }, action);
    await recorder.current.flush();
    try {
      const response = await fetch(`/api/projects/${pid}${path}`, {
        method,
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Trace-Session": recorder.current.id,
          "X-Trace-Action": action,
        },
        body: JSON.stringify(body),
      });
      const result = await response.json();
      if (!response.ok)
        throw new Error(result.detail || "Не удалось сохранить график");
      if (result.tasks) {
        applyPlan(result);
        if (old) setUndo(old);
      }
      await record("action.succeeded", { kind }, action, {
        ok: true,
        task_id: old?.id,
      });
      await recorder.current.flush();
      setEditor(null);
      setPopup(null);
      setPreview(null);
      setNotice("График сохранён");
      return result;
    } catch (e) {
      setError((e as Error).message);
      setPreview(null);
      await record("action.failed", { kind }, action, {
        ok: false,
        error: (e as Error).message,
      });
    } finally {
      setBusy(false);
    }
  }
  function selectTask(t: Task, edit = false) {
    setSelected(t.id);
    void record("selection.change", { task_id: t.id, code: t.code });
    if (edit) {
      setEditor({ ...t, ...inputTask(t), id: t.id });
      setError("");
    }
  }
  function newTask(startDate?: string) {
    const codes = new Set(tasks.map((t) => t.code));
    let n = 1;
    const code = (i: number) => String(i).padStart(2, "0");
    while (codes.has(code(n))) n++;
    setSelected("");
    setEditor({
      code: code(n),
      title: "",
      start_date: startDate || iso(start),
      duration_days: 1,
      predecessor_ids: [],
      version: 1,
      ...(persistedSchedule ? { section: "Основные работы", unit: "шт", volume: 1, axis_id: null, pk_start: null, pk_end: null } : {}),
    });
    setError("");
    void record("ui.click", {
      target: "task.new",
      start_date: startDate || iso(start),
    });
  }
  function changeView(next: string) {
    void record("view.change", { from: view, to: next });
    setView(next);
    setError("");
    if (next === "recorder") void loadRecordings();
  }
  async function loadRecordings(sid = traceId || recorder.current?.id) {
    try {
      await recorder.current?.flush();
      const list = await api(`/projects/${pid}/recorder/sessions`);
      setSessions(list);
      const target = list.some((s: Obj) => s.id === sid) ? sid : list[0]?.id;
      if (target) {
        setTraceId(target);
        const data = await api(
          `/projects/${pid}/recorder/sessions/${target}/events?limit=500`,
        );
        setEvents(data.items);
        setEventCount(data.total);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => {
    if (view !== "recorder" || !pid) return;
    const timer = setInterval(() => void loadRecordings(), 5000);
    return () => clearInterval(timer);
  }, [view, pid, traceId]);
  async function exportTrace() {
    try {
      await record("export.requested", { session_id: traceId });
      await recorder.current?.flush();
      await recorder.current?.flush();
      const r = await fetch(
        `/api/projects/${pid}/recorder/sessions/${traceId}/export`,
      );
      if (!r.ok) throw new Error("Не удалось выгрузить запись");
      const blob = await r.blob(),
        url = URL.createObjectURL(blob),
        a = document.createElement("a");
      a.href = url;
      a.download = `ksg-session-${traceId}.jsonl`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice("JSONL выгружен");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  function onDragStart(e: React.PointerEvent, task: Task, mode: string) {
    if (!editable || busy || !recordStatus.ready || e.button !== 0) return;
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    setSelected(task.id);
    drag.current = {
      task,
      mode,
      x: e.clientX,
      y: e.clientY,
      time: performance.now(),
      samples: [[0, 0, 0]],
      delta: 0,
    };
  }
  function onDragMove(e: React.PointerEvent) {
    const g = drag.current;
    if (!g) return;
    const delta = Math.round((e.clientX - g.x) / scale);
    g.delta = delta;
    if (g.samples.length < 100)
      g.samples.push([
        Math.round(e.clientX - g.x),
        Math.round(e.clientY - g.y),
        Math.round(performance.now() - g.time),
      ]);
    let begin = g.task.start_date,
      duration = g.task.duration_days;
    if (g.mode === "move") begin = shift(begin, delta);
    else if (g.mode === "end") duration = Math.max(1, duration + delta);
    else {
      const d = Math.min(delta, duration - 1);
      begin = shift(begin, d);
      duration -= d;
    }
    setPreview({
      id: g.task.id,
      start_date: begin,
      end_date: shift(begin, duration - 1),
      duration_days: duration,
    });
  }
  function onDragEnd(e: React.PointerEvent) {
    const g = drag.current;
    if (!g) return;
    drag.current = null;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      /* Capture may already be released. */
    }
    const delta = Math.round((e.clientX - g.x) / scale);
    if (!delta) {
      setPreview(null);
      return;
    }
    lastDrag.current = performance.now();
    let begin = g.task.start_date,
      duration = g.task.duration_days;
    if (g.mode === "move") begin = shift(begin, delta);
    else if (g.mode === "end") duration = Math.max(1, duration + delta);
    else {
      const d = Math.min(delta, duration - 1);
      begin = shift(begin, d);
      duration -= d;
    }
    void record("gesture", {
      task_id: g.task.id,
      operation: g.mode,
      delta_days: delta,
      path: g.samples,
      elapsed_ms: Math.round(performance.now() - g.time),
      from: { start: g.task.start_date, duration: g.task.duration_days },
      to: { start: begin, duration },
    });
    void mutate(
      g.mode === "move" ? "task.move" : "task.resize",
      `/schedule/tasks/${g.task.id}`,
      "PUT",
      { ...inputTask(g.task), start_date: begin, duration_days: duration },
      g.task,
    );
  }
  const display = (t: Task) =>
    preview?.id === t.id ? { ...t, ...preview } : t;
  const daysList = Array.from({ length: days }, (_, i) => start + i);
  const months: { label: string; offset: number; count: number }[] = [];
  daysList.forEach((d, i) => {
    const label = new Date(d * 86400000).toLocaleDateString("ru-RU", {
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    });
    const last = months[months.length - 1];
    if (last?.label === label) last.count++;
    else months.push({ label, offset: i, count: 1 });
  });
  const trackClick = (e: React.MouseEvent) => {
    const target = (e.target as HTMLElement).closest<HTMLElement>(
      "button,[data-track]",
    );
    if (target)
      void record("ui.click", {
        target:
          target.dataset.track ||
          target.getAttribute("aria-label") ||
          target.textContent?.trim().slice(0, 120) ||
          "control",
        task_id: target.dataset.taskId || null,
      });
  };

  if (boot) return <div className="ksg-boot">Открываем график…</div>;
  if (!user)
    return (
      <div className="ksg-login">
        <div className="login-brand">
          <span className="brand-mark">
            <CalendarDays size={24} />
          </span>
          <b>КСГ</b>
          <span>Контрольно-сетевой график</span>
        </div>
        <div className="login-card">
          <div className="login-example">
            <div className="mini-ruler">1　2　3　4　5　6　7　8</div>
            {[6, 2, 3, 5].map((n, i) => (
              <div key={i}>
                <span>{String(i + 1).padStart(2, "0")}</span>
                <i style={{ width: n * 28, marginLeft: i > 1 ? 168 : 0 }} />
              </div>
            ))}
          </div>
          <h1>Работы. Сроки. Связи.</h1>
          <p>
            Диаграмма Ганта и сетевой график.
            <br />
            Действия в графике сохраняются в чёрный ящик.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setBusy(true);
              api("/auth/login", "POST", login)
                .then(bootstrap)
                .catch((e) => setError(e.message))
                .finally(() => setBusy(false));
            }}
          >
            <label>
              Логин
              <input
                name="email"
                type="email"
                value={login.email}
                onChange={(e) => setLogin({ ...login, email: e.target.value })}
                required
                autoComplete="username"
              />
            </label>
            <label>
              Пароль
              <input
                name="password"
                type="password"
                value={login.password}
                onChange={(e) =>
                  setLogin({ ...login, password: e.target.value })
                }
                required
                autoComplete="current-password"
              />
            </label>
            {error && (
              <div className="ksg-error" role="alert">
                {error}
              </div>
            )}
            <button className="ksg-primary full" disabled={busy}>
              Открыть график <ArrowRight size={16} />
            </button>
          </form>
          <div className="demo-accounts">
            <span className="demo-accounts-label">Быстрый вход для демо:</span>
            <div className="demo-buttons">
              <button
                type="button"
                className="demo-account-btn"
                disabled={busy}
                onClick={() => {
                  const creds = {
                    email: "planner@demo.local",
                    password: "d7502a427c346a41a47a66f554b9b8a2d5069bbd1b952e26",
                  };
                  setLogin(creds);
                  setBusy(true);
                  api("/auth/login", "POST", creds)
                    .then(bootstrap)
                    .catch((e) => setError(e.message))
                    .finally(() => setBusy(false));
                }}
              >
                <b>Мария Соколова</b> · Планировщик (создание, связывание, расчёт)
              </button>
              <button
                type="button"
                className="demo-account-btn"
                disabled={busy}
                onClick={() => {
                  const creds = {
                    email: "inspector@demo.local",
                    password: "d7502a427c346a41a47a66f554b9b8a2d5069bbd1b952e26",
                  };
                  setLogin(creds);
                  setBusy(true);
                  api("/auth/login", "POST", creds)
                    .then(bootstrap)
                    .catch((e) => setError(e.message))
                    .finally(() => setBusy(false));
                }}
              >
                <b>Дмитрий Орлов</b> · Инспектор стройконтроля (только чтение)
              </button>
            </div>
          </div>
          <small>Запись начинается после входа. Пароль не записывается.</small>
        </div>
      </div>
    );
  return (
    <div
      className="planner-shell"
      onClickCapture={trackClick}
      onFocusCapture={(e) => {
        const t = e.target as HTMLInputElement;
        if (["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))
          void record("field.focus", {
            field: t.name || t.getAttribute("aria-label") || "field",
          });
      }}
      onBlurCapture={(e) => {
        const t = e.target as HTMLInputElement;
        if (
          ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) &&
          t.type !== "password"
        )
          void record("field.commit", {
            field: t.name || t.getAttribute("aria-label") || "field",
            value: t.value.slice(0, 2000),
          });
      }}
    >
      <header className="ksg-header">
        <div className="ksg-logo">
          <span className="brand-mark">
            <CalendarDays size={21} />
          </span>
          <b>КСГ</b>
          <span className="logo-divider" />
          <span>Контрольно-сетевой график</span>
        </div>
        <div className="project-switch">
          <select
            name="project"
            aria-label="График"
            value={pid}
            onChange={(e) => {
              void record("selection.change", {
                target: "project",
                from: pid,
                to: e.target.value,
              });
              setPid(e.target.value);
            }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
        <div className="profile">
          <div className="profile-info">
            <span className="profile-name">{user.name}</span>
            <span
              className={`profile-badge ${
                user.email === "planner@demo.local" || editable
                  ? "badge-planner"
                  : user.email === "inspector@demo.local"
                  ? "badge-inspector"
                  : user.email === "admin@demo.local"
                  ? "badge-admin"
                  : user.email === "customer@demo.local"
                  ? "badge-customer"
                  : user.email === "contractor@demo.local"
                  ? "badge-contractor"
                  : "badge-inspector"
              }`}
            >
              {user.email === "planner@demo.local" || editable
                ? "Планировщик · Редактирование КСГ"
                : user.email === "inspector@demo.local"
                ? "Инспектор · Только чтение"
                : user.email === "admin@demo.local"
                ? "Администратор · Управление"
                : user.email === "customer@demo.local"
                ? "Заказчик · Просмотр и приёмка"
                : user.email === "contractor@demo.local"
                ? "Генподрядчик · Исполнение"
                : "Только чтение"}
            </span>
          </div>
          <button
            className="ksg-icon"
            title="Выйти из системы"
            aria-label="Выйти"
            onClick={async () => {
              await recorder.current?.stop();
              await api("/auth/logout", "POST");
              setUser(null);
              setPlan(null);
              setPid("");
              setLogin({ ...login, password: "" });
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </header>
      <div className="ksg-tabs">
        <div>
          {[
            ["gantt", "Диаграмма Ганта", CalendarDays],
            ["network", "Сетевой график", GitBranch],
            ["linear", "Карта участков", MapIcon],
            ["alerts", "Алерты", Bell],
            ["playback", "Плейбэк", History],
            ["modules", "Модули", Plug],
            ["recorder", "Чёрный ящик", Activity],
          ].map(([key, title, Icon]: any) => (
            <button
              key={key}
              className={view === key ? "active" : ""}
              onClick={() => changeView(key)}
            >
              <Icon size={16} />
              {title}
              {key === "recorder" && <span className="tab-tag">REC</span>}
              {key === "alerts" && (plan?.alerts?.length || 0) > 0 && (
                <span className="tab-tag">{plan?.alerts?.length}</span>
              )}
            </button>
          ))}
        </div>
        <button
          className={`rec-indicator ${recordStatus.error ? "bad" : ""}`}
          onClick={() => changeView("recorder")}
          title={recordStatus.error || "Действия внутри графика записываются"}
        >
          <i />
          {recordStatus.error
            ? "Ошибка отправки записи"
            : recordStatus.ready
              ? "Запись действий включена"
              : "Подключаем запись…"}
          {recordStatus.pending > 0 && (
            <span> · в очереди {recordStatus.pending}</span>
          )}
        </button>
      </div>
      <main className="ksg-main">
        {error && (
          <div className="ksg-error" role="alert">
            <TriangleAlert size={16} />
            <span>{error}</span>
            <button
              className="ksg-icon"
              aria-label="Закрыть ошибку"
              onClick={() => setError("")}
            >
              <X size={15} />
            </button>
          </div>
        )}
        {!pid ? (
          <div className="ksg-empty">
            Нет доступных графиков для этого пользователя.
          </div>
        ) : !plan ? (
          <div className="ksg-empty">Загрузка графика…</div>
        ) : (
          <>
            <div className="board-heading">
              <div className="board-title-group">
                <h1>{plan.project.name}</h1>
                  {serverCapabilities?.costs === false && (
                    <p className="editor-help">Стоимость и ресурсы в аналитике пока оценочные, не подтверждены учётными данными.</p>
                  )}
                <div className="board-stats-chips">
                  <span className="stats-chip">{tasks.length} работ</span>
                  <span className="stats-chip">{duration} дн.</span>
                  <span className="stats-chip">{plan.links.length} связей</span>
                </div>
              </div>
              {view === "modules" ? (
                <button
                  className="ksg-button new-project compact"
                  onClick={() =>
                    setPopup({
                      kind: "module",
                      name: "",
                      module_kind: "custom",
                      description: "",
                    })
                  }
                  disabled={!editable || serverCapabilities?.modules === false}
                >
                  <Plus size={15} />
                  Новый модуль
                </button>
              ) : (
                <button
                  className="ksg-button new-project compact"
                  onClick={() =>
                    setPopup({
                      kind: "project",
                      name: "",
                      code: "",
                      start_date: nowDate(),
                    })
                  }
                  disabled={!editable}
                >
                  <Plus size={15} />
                  Новый график
                </button>
              )}
            </div>
            {view !== "recorder" && view !== "playback" && view !== "modules" && !editable && (
              <div className="readonly-banner">
                <ShieldCheck size={16} />
                <span>
                  Режим <b>«Только чтение»</b> ({user.name}). Создание, редактирование и связывание работ доступны роли <b>«Планировщик»</b> (Мария Соколова).
                </span>
              </div>
            )}
            {["gantt", "network", "linear"].includes(view) && (
              <div className="ksg-toolbar">
                <div className="toolbar-group">
                  <button
                    className="ksg-primary"
                    onClick={() => newTask()}
                    disabled={!editable || busy || !recordStatus.ready}
                  >
                    <Plus size={16} />
                    Работа
                  </button>
                  <button
                    className="ksg-button"
                    onClick={() =>
                      setPopup({
                        kind: "link",
                        from: tasks[0]?.id || "",
                        to: selected || tasks[1]?.id || "",
                      })
                    }
                    disabled={!editable || busy || tasks.length < 2}
                  >
                    <Link2 size={15} />
                    Связать
                  </button>
                  <button
                    className="ksg-button"
                    onClick={() =>
                      setPopup({
                        kind: "calculate",
                        start_date: plan.project.start_date,
                      })
                    }
                    disabled={!editable || busy || !tasks.length}
                  >
                    <RefreshCw size={14} />
                    Рассчитать по связям
                  </button>
                  <button
                    className="ksg-icon"
                    title="Отменить последнее изменение работы"
                    aria-label="Отменить изменение"
                    disabled={!undo || busy || !editable}
                    onClick={() => {
                      if (!undo) return;
                      const current = byId.get(undo.id);
                      if (current && current.version !== undo.version + 1) {
                        setError("Работа изменилась после последнего действия. Отмена недоступна.");
                        return;
                      }
                      if (current)
                        void mutate(
                          "task.undo",
                          `/schedule/tasks/${undo.id}`,
                          "PUT",
                          { ...inputTask(undo), version: current.version,
                            ...(detailsEditable ? { section: undo.section, unit: undo.unit, volume: undo.volume,
                              axis_id: (undo as Task & { axis_id?: string | null }).axis_id ?? null,
                              pk_start: undo.pk_start ?? null, pk_end: undo.pk_end ?? null } : {}) },
                          current,
                        );
                    }}
                  >
                    <ArrowLeft size={16} />
                  </button>
                </div>
                <div className="toolbar-group right">
                  <div className="ksg-search">
                    <Search size={14} />
                    <input
                      aria-label="Поиск работ"
                      name="search"
                      placeholder="Найти работу"
                      value={query}
                      onChange={(e) => {
                        const value = e.target.value;
                        setQuery(value);
                        clearTimeout(searchTimer.current);
                        searchTimer.current = setTimeout(
                          () => void record("filter.change", { query: value }),
                          350,
                        );
                      }}
                    />
                  </div>
                  {view === "gantt" && (
                    <>
                      <button
                        className="ksg-icon"
                        aria-label="Предыдущая неделя"
                        onClick={() => {
                          setPan(start - 7);
                          void record("scroll", {
                            calendar_start: iso(start - 7),
                            method: "previous_week",
                          });
                        }}
                      >
                        <ArrowLeft size={14} />
                      </button>
                      <button
                        className="ksg-button compact"
                        onClick={() => {
                          setPan(null);
                          if (grid.current) grid.current.scrollLeft = 0;
                          void record("zoom.change", { method: "fit_project" });
                        }}
                      >
                        Весь график
                      </button>
                      <button
                        className="ksg-icon"
                        aria-label="Следующая неделя"
                        onClick={() => {
                          setPan(start + 7);
                          void record("scroll", {
                            calendar_start: iso(start + 7),
                            method: "next_week",
                          });
                        }}
                      >
                        <ArrowRight size={14} />
                      </button>
                      <select
                        aria-label="Масштаб"
                        name="zoom"
                        value={scale}
                        onChange={(e) => {
                          setScale(Number(e.target.value));
                          void record("zoom.change", {
                            from: scale,
                            to: Number(e.target.value),
                          });
                        }}
                      >
                        <option value={44}>Дни</option>
                        <option value={28}>Компактно</option>
                        <option value={18}>Недели</option>
                      </select>
                    </>
                  )}
                </div>
              </div>
            )}
            {["gantt", "network", "linear"].includes(view) && (
              <div className="board-meta">
                <div>
                  <span className="legend normal" />
                  Работа <span className="legend critical" />
                  Критический путь{" "}
                  <label className="critical-toggle">
                    <input
                      type="checkbox"
                      checked={criticalOn}
                      onChange={(e) => {
                        setCriticalOn(e.target.checked);
                        void record("view.change", {
                          critical_path: e.target.checked,
                        });
                      }}
                    />
                    Показать
                  </label>
                </div>
                <span>
                  {metrics.conflicts.length ? (
                    <span className="conflict-label">
                      <TriangleAlert size={13} />
                      {metrics.conflicts.length} нарушений связей
                    </span>
                  ) : (
                    <span className="links-ok">
                      <Check size={13} />
                      Связи согласованы
                    </span>
                  )}
                  <span className="meta-divider">·</span>Расчётный минимум:{" "}
                  <b>{metrics.duration} дн.</b>
                </span>
              </div>
            )}
            {view === "gantt" && (() => {
              const togglePanel = (key: PanelKey) =>
                setSpiderPanels((prev) =>
                  prev.map((p) => (p.key === key ? { ...p, enabled: !p.enabled } : p)),
                );
              const changePlacement = (key: PanelKey, placement: PanelPlacement) =>
                setSpiderPanels((prev) =>
                  prev.map((p) => (p.key === key ? { ...p, placement } : p)),
                );
              const movePanel = (key: PanelKey, dir: "up" | "down") =>
                setSpiderPanels((prev) => {
                  const cur = prev.find((p) => p.key === key);
                  if (!cur) return prev;
                  const sameZone = prev.filter((p) => p.enabled && p.placement === cur.placement);
                  const idx = sameZone.findIndex((p) => p.key === key);
                  if (dir === "up" && idx === 0 && cur.placement === "below") {
                    return prev.map((p) => (p.key === key ? { ...p, placement: "above" } : p));
                  }
                  if (dir === "down" && idx === sameZone.length - 1 && cur.placement === "above") {
                    return prev.map((p) => (p.key === key ? { ...p, placement: "below" } : p));
                  }
                  const swapWith = dir === "up" ? sameZone[idx - 1] : sameZone[idx + 1];
                  if (!swapWith) return prev;
                  const next = [...prev];
                  const a = next.findIndex((p) => p.key === key);
                  const b = next.findIndex((p) => p.key === swapWith.key);
                  [next[a], next[b]] = [next[b], next[a]];
                  return next;
                });
              const dragFloating = (key: PanelKey, x: number, y: number) =>
                setSpiderPanels((prev) =>
                  prev.map((p) => (p.key === key ? { ...p, x, y } : p)),
                );
              return (
              <>
              <SpiderCatalogBar
                open={catalogOpen}
                onToggleOpen={() => setCatalogOpen((v) => !v)}
                columns={extraCols}
                onToggleColumn={(k) =>
                  setExtraCols((prev) => ({ ...prev, [k]: !prev[k] }))
                }
                panels={spiderPanels}
                onTogglePanel={togglePanel}
                onChangePlacement={changePlacement}
              />
              <SpiderPanelsZone
                zone="above"
                projectName={plan.project.name}
                projectStart={plan.project.start_date}
                tasks={tasks}
                panels={spiderPanels}
                onTogglePanel={togglePanel}
                onMovePanel={movePanel}
                onChangePlacement={changePlacement}
                onDragFloating={dragFloating}
                onSelectTask={(taskId) => {
                  const found = byId.get(taskId);
                  if (found) selectTask(found, true);
                }}
              />
              <section
                className="gantt-surface"
                style={{ height: ganttHeight, flex: "none" }}
              >
                <div
                  className="gantt-scroll"
                  ref={grid}
                  onWheel={(e) => {
                    const el = e.currentTarget;
                    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
                    const noVertScroll = el.scrollHeight <= el.clientHeight + 2;
                    const atTop = el.scrollTop <= 0 && e.deltaY < 0;
                    const atBottom =
                      el.scrollTop + el.clientHeight >= el.scrollHeight - 2 &&
                      e.deltaY > 0;
                    if (noVertScroll || atTop || atBottom) {
                      const main = el.closest(".ksg-main");
                      if (main) main.scrollTop += e.deltaY;
                    }
                  }}
                  onScroll={() => {
                    clearTimeout(scrollTimer.current);
                    scrollTimer.current = setTimeout(
                      () =>
                        void record("scroll", {
                          left: grid.current?.scrollLeft || 0,
                          top: grid.current?.scrollTop || 0,
                          method: "scrollbar",
                        }),
                      300,
                    );
                  }}
                >
                  <div
                    className="gantt-content"
                    style={{ width: leftWidth + width, minWidth: "100%" }}
                  >
                    <div className="gantt-head">
                      <div
                        className="task-head"
                        style={{ width: leftWidth, gridTemplateColumns: gridCols }}
                      >
                        <span />
                        <span>Код</span>
                        <span>Работа</span>
                        <span>Дней</span>
                        <span>Предшественники</span>
                        <span>%</span>
                        {extraCols.cost && <span>Расходы</span>}
                        {extraCols.volume && <span>Объём</span>}
                        {extraCols.hours && <span>Часы</span>}
                        {extraCols.float && <span>Резерв</span>}
                        {extraCols.resource && <span>Ресурс</span>}
                      </div>
                      <div className="time-head" style={{ width }}>
                        <div className="months">
                          {months.map((m) => (
                            <span
                              key={m.label + ":" + m.offset}
                              style={{
                                left: m.offset * scale,
                                width: m.count * scale,
                              }}
                            >
                              {m.label}
                            </span>
                          ))}
                        </div>
                        <div className="days">
                          {daysList.map((d, i) => {
                            const dt = new Date(d * 86400000),
                              weekend = [0, 6].includes(dt.getUTCDay());
                            return (
                              <div
                                key={d}
                                className={`${weekend ? "weekend" : ""} ${d === today ? "today" : ""}`}
                                style={{ width: scale, left: i * scale }}
                              >
                                {scale >= 28 || dt.getUTCDay() === 1 ? (
                                  <b>{dt.getUTCDate()}</b>
                                ) : null}
                                {scale >= 36 && (
                                  <small>
                                    {
                                      [
                                        "вс",
                                        "пн",
                                        "вт",
                                        "ср",
                                        "чт",
                                        "пт",
                                        "сб",
                                      ][dt.getUTCDay()]
                                    }
                                  </small>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                    <div
                      className="gantt-body"
                      style={{
                        minHeight: Math.max(324, visible.length * rowHeight),
                      }}
                    >
                      {visible.map((source, index) => {
                        const t = display(source),
                          isCritical = criticalOn && metrics.critical.has(t.id),
                          conflict = metrics.conflicts.some(
                            (c) => c.to === t.id,
                          );
                        return (
                          <div
                            className={`gantt-row ${selected === t.id ? "selected" : ""}`}
                            style={{ height: rowHeight }}
                            key={t.id}
                          >
                            <div
                              className="task-cells"
                              style={{ width: leftWidth, gridTemplateColumns: gridCols }}
                              onClick={() => selectTask(source)}
                              onDoubleClick={() => selectTask(source, true)}
                              data-track="task.row"
                              data-task-id={t.id}
                            >
                              <span className="row-number">{index + 1}</span>
                              <b className="task-code">{t.code}</b>
                              <button
                                className="task-title"
                                title={t.title}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  selectTask(source, true);
                                }}
                              >
                                {t.title}
                              </button>
                              <span className="task-duration">
                                {t.duration_days}
                              </span>
                              <span className="task-preds">
                                {t.predecessor_ids
                                  .map((p: string) => byId.get(p)?.code)
                                  .filter(Boolean)
                                  .join(", ") || "—"}
                              </span>
                              <span className="task-progress" style={{color: t.progress_pct >= 100 ? '#16a34a' : t.progress_pct > 0 ? '#2563eb' : '#94a3b8'}}>
                                {t.progress_pct == null ? '—' : `${t.progress_pct}%`}
                              </span>
                              {extraCols.cost && (
                                <span className="task-extra" title={`План: ${taskCostPlan(t).toLocaleString("ru-RU")} ₽`}>
                                  {fmtMoneyShort(taskCostPlan(t))}
                                </span>
                              )}
                              {extraCols.volume && (
                                <span className="task-extra">
                                  {t.actual_volume}/{t.volume} {t.unit}
                                </span>
                              )}
                              {extraCols.hours && (
                                <span className="task-extra">
                                  {t.duration_days * 8}ч
                                </span>
                              )}
                              {extraCols.float && (
                                <span className="task-extra">
                                  {metrics.totalFloat.get(t.id) ?? 0}д
                                </span>
                              )}
                              {extraCols.resource && (
                                <span className="task-extra res" title={taskResource(t).name}>
                                  {taskResource(t).name}
                                </span>
                              )}
                            </div>
                            <div
                              className="timeline-row"
                              style={{
                                width,
                                backgroundSize: `${scale}px 100%`,
                              }}
                              onDoubleClick={(e) => {
                                if (editable && e.target === e.currentTarget) {
                                  const rect =
                                    e.currentTarget.getBoundingClientRect();
                                  newTask(
                                    iso(
                                      start +
                                        Math.floor(
                                          (e.clientX - rect.left) / scale,
                                        ),
                                    ),
                                  );
                                }
                              }}
                            >
                              {daysList
                                .filter((d) =>
                                  [0, 6].includes(
                                    new Date(d * 86400000).getUTCDay(),
                                  ),
                                )
                                .map((d) => (
                                  <i
                                    className="weekend-cell"
                                    key={d}
                                    style={{
                                      left: (d - start) * scale,
                                      width: scale,
                                    }}
                                  />
                                ))}
                              <div
                                className={`gantt-bar ${isCritical ? "is-critical" : ""} ${conflict ? "has-conflict" : ""} ${preview?.id === t.id ? "dragging" : ""}`}
                                style={{
                                  left: (day(t.start_date) - start) * scale + 2,
                                  width: Math.max(
                                    6,
                                    t.duration_days * scale - 4,
                                  ),
                                }}
                                role="button"
                                tabIndex={0}
                                aria-label={`Работа ${t.code}: ${t.title}, ${t.duration_days} дней`}
                                data-track="task.bar"
                                data-task-id={t.id}
                                title={`${t.code} · ${t.title}\n${dateLabel(t.start_date)} — ${dateLabel(t.end_date)} · ${t.duration_days} дн.\n${editable ? "Перетащите для переноса. Стрелки ← → сдвигают на день." : ""}`}
                                onPointerDown={(e) =>
                                  onDragStart(e, source, "move")
                                }
                                onPointerMove={onDragMove}
                                onPointerUp={onDragEnd}
                                onPointerCancel={() => {
                                  drag.current = null;
                                  setPreview(null);
                                }}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  if (
                                    performance.now() - lastDrag.current >
                                    250
                                  )
                                    selectTask(source);
                                }}
                                onDoubleClick={(e) => {
                                  e.stopPropagation();
                                  selectTask(source, true);
                                }}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter")
                                    selectTask(source, true);
                                  if (
                                    editable &&
                                    !busy &&
                                    ["ArrowLeft", "ArrowRight"].includes(e.key)
                                  ) {
                                    e.preventDefault();
                                    const delta =
                                      e.key === "ArrowLeft" ? -1 : 1;
                                    void record("gesture", {
                                      task_id: t.id,
                                      operation: "keyboard_move",
                                      delta_days: delta,
                                    });
                                    void mutate(
                                      "task.move",
                                      `/schedule/tasks/${t.id}`,
                                      "PUT",
                                      {
                                        ...inputTask(source),
                                        start_date: shift(
                                          source.start_date,
                                          delta,
                                        ),
                                      },
                                      source,
                                    );
                                  }
                                }}
                              >
                                {t.progress_pct > 0 && (
                                  <span className="bar-progress" style={{width: `${Math.min(100, t.progress_pct)}%`}} />
                                )}
                                {editable && (
                                  <span
                                    className="bar-handle start"
                                    aria-label={`Начало ${t.code}`}
                                    onPointerDown={(e) =>
                                      onDragStart(e, source, "start")
                                    }
                                  />
                                )}
                                {t.duration_days * scale > 42 && (
                                  <span className="bar-label">
                                    <span>{t.title}</span>
                                    <small>{t.duration_days} дн.</small>
                                  </span>
                                )}
                                {editable && (
                                  <span
                                    className="bar-handle end"
                                    aria-label={`Длительность ${t.code}`}
                                    onPointerDown={(e) =>
                                      onDragStart(e, source, "end")
                                    }
                                  />
                                )}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                      <svg
                        className="dependency-overlay"
                        style={{
                          left: leftWidth,
                          width,
                          height: Math.max(324, visible.length * rowHeight),
                        }}
                        aria-label="Связи между работами"
                      >
                        <defs>
                          <marker
                            id="gantt-arrow"
                            markerWidth="7"
                            markerHeight="7"
                            refX="5"
                            refY="3.5"
                            orient="auto"
                          >
                            <path d="M0 0 L7 3.5 L0 7" fill="#475569" />
                          </marker>
                          <marker
                            id="gantt-warning"
                            markerWidth="7"
                            markerHeight="7"
                            refX="5"
                            refY="3.5"
                            orient="auto"
                          >
                            <path d="M0 0 L7 3.5 L0 7" fill="#dc2626" />
                          </marker>
                        </defs>
                        {plan.links.map((link) => {
                          const a = visible.findIndex(
                              (t) => t.id === link.from,
                            ),
                            b = visible.findIndex((t) => t.id === link.to);
                          if (a < 0 || b < 0) return null;
                          const from = display(visible[a]),
                            to = display(visible[b]),
                            sx = (day(from.end_date) - start + 1) * scale - 1,
                            tx = (day(to.start_date) - start) * scale,
                            sy = a * rowHeight + rowHeight / 2,
                            ty = b * rowHeight + rowHeight / 2;
                          const warning =
                            day(to.start_date) <= day(from.end_date);
                          const d =
                            tx - sx > 14
                              ? `M${sx} ${sy} H${sx + 10} V${ty} H${tx - 3}`
                              : `M${sx} ${sy} H${sx + 10} V${sy + 22} H${tx - 10} V${ty} H${tx - 3}`;
                          return (
                            <path
                              key={link.id}
                              d={d}
                              fill="none"
                              stroke={warning ? "#dc2626" : "#475569"}
                              strokeWidth={1.8}
                              strokeLinejoin="round"
                              markerEnd={`url(#${warning ? "gantt-warning" : "gantt-arrow"})`}
                            />
                          );
                        })}
                        {today >= start && today < start + days && (
                          <line
                            className="today-line"
                            x1={(today - start) * scale + scale / 2}
                            x2={(today - start) * scale + scale / 2}
                            y1={0}
                            y2={Math.max(324, visible.length * rowHeight)}
                          />
                        )}
                      </svg>
                      {!visible.length && (
                        <div
                          className="empty-chart"
                          style={{ left: leftWidth }}
                        >
                          Нет работ
                          {query
                            ? " по этому запросу"
                            : ". Добавьте первую работу в график."}
                        </div>
                      )}
                    </div>
                    {editable && (
                      <button
                        className="add-row"
                        style={{ width: leftWidth }}
                        onClick={() => newTask()}
                        disabled={busy || !recordStatus.ready}
                      >
                        <Plus size={15} />
                        Добавить работу
                      </button>
                    )}
                  </div>
                </div>
                <div className="gantt-footer">
                  <span>
                    {dateLabel(iso(start))} — {dateLabel(iso(start + days - 1))}{" "}
                    <span>·</span> календарные дни, выходные выделены
                  </span>
                  <span>
                    <GripVertical size={13} /> Перенос — за полосу ·
                    длительность — за край
                  </span>
                </div>
                <div
                  className="gantt-resizer"
                  title="Потяните вверх или вниз, чтобы растянуть или сжать окно графика (двойной клик — по всем работам)"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    const startY = e.clientY;
                    const startH = ganttHeight;
                    const onMove = (ev: MouseEvent) => {
                      setGanttHeight(
                        Math.max(280, Math.min(2400, startH + ev.clientY - startY)),
                      );
                    };
                    const onUp = () => {
                      window.removeEventListener("mousemove", onMove);
                      window.removeEventListener("mouseup", onUp);
                    };
                    window.addEventListener("mousemove", onMove);
                    window.addEventListener("mouseup", onUp);
                  }}
                  onDoubleClick={() => {
                    const full = Math.max(420, visible.length * rowHeight + 135);
                    setGanttHeight((h) => (Math.abs(h - full) < 20 ? 560 : full));
                  }}
                >
                  <span className="gantt-resizer-bar" />
                  <small>
                    Высота графика: {ganttHeight}px — потяните, чтобы растянуть
                  </small>
                </div>
              </section>
              <SpiderPanelsZone
                zone="below"
                projectName={plan.project.name}
                projectStart={plan.project.start_date}
                tasks={tasks}
                panels={spiderPanels}
                onTogglePanel={togglePanel}
                onMovePanel={movePanel}
                onChangePlacement={changePlacement}
                onDragFloating={dragFloating}
                onSelectTask={(taskId) => {
                  const found = byId.get(taskId);
                  if (found) selectTask(found, true);
                }}
              />
              <SpiderPanelsZone
                zone="floating"
                projectName={plan.project.name}
                projectStart={plan.project.start_date}
                tasks={tasks}
                panels={spiderPanels}
                onTogglePanel={togglePanel}
                onMovePanel={movePanel}
                onChangePlacement={changePlacement}
                onDragFloating={dragFloating}
                onSelectTask={(taskId) => {
                  const found = byId.get(taskId);
                  if (found) selectTask(found, true);
                }}
              />
            </>
            );
            })()}
            {view === "network" &&
              (() => {
                const levels = new Map<number, Task[]>();
                visible.forEach((t) =>
                  levels.set(metrics.rank.get(t.id) || 0, [
                    ...(levels.get(metrics.rank.get(t.id) || 0) || []),
                    t,
                  ]),
                );
                const maxRows = Math.max(
                    1,
                    ...[...levels.values()].map((v) => v.length),
                  ),
                  positions = new Map<string, { x: number; y: number }>();
                levels.forEach((list, rank) =>
                  list.forEach((t, i) =>
                    positions.set(t.id, {
                      x: 40 + rank * 235,
                      y: 45 + (maxRows - list.length) * 53 + i * 106,
                    }),
                  ),
                );
                const svgWidth = Math.max(
                    980,
                    (Math.max(0, ...levels.keys()) + 1) * 235 + 50,
                  ),
                  svgHeight = Math.max(380, maxRows * 106 + 100);
                return (
                  <section className="network-surface">
                    <div className="network-caption">
                      <GitBranch size={17} />
                      <span>
                        Работы связаны по правилу «окончание → начало»
                      </span>
                      <small>Двойной клик по работе — редактировать</small>
                    </div>
                    <div className="network-scroll">
                      <svg
                        width={svgWidth}
                        height={svgHeight}
                        aria-label="Сетевая схема работ"
                      >
                        <defs>
                          <marker
                            id="net-arrow"
                            markerWidth="8"
                            markerHeight="8"
                            refX="7"
                            refY="4"
                            orient="auto"
                          >
                            <path d="M0 0 L8 4 L0 8" fill="#475569" />
                          </marker>
                        </defs>
                        {plan.links.map((l) => {
                          const a = positions.get(l.from),
                            b = positions.get(l.to);
                          if (!a || !b) return null;
                          const critical =
                            criticalOn &&
                            metrics.critical.has(l.from) &&
                            metrics.critical.has(l.to);
                          return (
                            <path
                              key={l.id}
                              d={`M${a.x + 180} ${a.y + 35} C${a.x + 210} ${a.y + 35},${b.x - 30} ${b.y + 35},${b.x - 5} ${b.y + 35}`}
                              fill="none"
                              stroke={critical ? "#dc2626" : "#64748b"}
                              strokeWidth={critical ? 2.5 : 1.8}
                              markerEnd="url(#net-arrow)"
                            />
                          );
                        })}
                        {visible.map((t) => {
                          const p = positions.get(t.id)!;
                          return (
                            <g
                              key={t.id}
                              transform={`translate(${p.x},${p.y})`}
                              className={`network-node ${criticalOn && metrics.critical.has(t.id) ? "critical" : ""} ${selected === t.id ? "selected" : ""}`}
                              role="button"
                              tabIndex={0}
                              aria-label={`Работа ${t.code}: ${t.title}`}
                              onClick={() => selectTask(t)}
                              onDoubleClick={() => selectTask(t, true)}
                              onKeyDown={(e) =>
                                e.key === "Enter" && selectTask(t, true)
                              }
                            >
                              <rect width={180} height={70} rx={7} />
                              <text className="node-code" x={14} y={26}>
                                {t.code}
                              </text>
                              <text
                                className="node-duration"
                                x={166}
                                y={26}
                                textAnchor="end"
                              >
                                {t.duration_days} дн.
                              </text>
                              <text className="node-title" x={14} y={50}>
                                {t.title.length > 23
                                  ? t.title.slice(0, 22) + "…"
                                  : t.title}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                    </div>
                    <div className="network-bottom">
                      Критический путь:{" "}
                      <b>
                        {tasks
                          .filter((t) => metrics.critical.has(t.id))
                          .map((t) => t.code)
                          .join(" → ") || "—"}
                      </b>
                      <span>
                        {metrics.duration} календарных дней по длительностям и
                        связям
                      </span>
                    </div>
                  </section>
                );
              })()}

            {/* ═══════════ КАРТА УЧАСТКОВ (ИНТЕРАКТИВНАЯ Ж/Д КАРТА) ═══════════ */}
            {view === "linear" && (() => {
              if (persistedSchedule && (plan.project.pk_start == null || plan.project.pk_end == null)) {
                return <section className="ksg-empty">Для проекта не задана железнодорожная ось.</section>;
              }
              const pkMin = plan.project.pk_start ?? 10000;
              const pkMax = plan.project.pk_end ?? 12000;
              const pkRange = Math.max(100, pkMax - pkMin);
              const fmtPk = (m: number) => `${Math.floor(m / 100)}+${String(m % 100).padStart(2, "0")}`;

              type Seg = { idx: number; label: string; sub: string; start: number; end: number };
              const zoneNames = [
                "Зона 1 · Подготовка и выемка",
                "Зона 2 · Земполотно и водоотвод",
                "Зона 3 · Балласт и укладка ВСП",
                "Зона 4 · СЦБ, рихтовка и приёмка",
              ];
              const segments: Seg[] =
                mapGranularity === "zones"
                  ? Array.from({ length: 4 }, (_, i) => {
                      const step = Math.round(pkRange / 4);
                      const s = pkMin + i * step;
                      const e = i === 3 ? pkMax : pkMin + (i + 1) * step;
                      return { idx: i, label: zoneNames[i], sub: `ПК ${fmtPk(s)} — ${fmtPk(e)}`, start: s, end: e };
                    })
                  : (() => {
                      const step = mapGranularity === "50m" ? 50 : 100;
                      const count = Math.max(1, Math.round(pkRange / step));
                      return Array.from({ length: count }, (_, i) => {
                        const s = pkMin + i * step;
                        const e = Math.min(pkMax, s + step);
                        return {
                          idx: i,
                          label: `Участок ПК ${fmtPk(s)} — ${fmtPk(e)}`,
                          sub: `${e - s} м`,
                          start: s,
                          end: e,
                        };
                      });
                    })();

              const segData = segments.map((seg) => {
                const segTasks = tasks.filter(
                  (t) => (!persistedSchedule || (t.pk_start != null && t.pk_end != null)) &&
                    (t.pk_start ?? pkMin) < seg.end && (t.pk_end ?? pkMax) > seg.start,
                );
                const pct = segTasks.length
                  ? Math.round(segTasks.reduce((acc, t) => acc + (t.progress_pct || 0), 0) / segTasks.length)
                  : 0;
                const segAlerts = (plan.alerts || []).filter((a) =>
                  segTasks.some((t) => t.id === a.task_id),
                );
                const hasCritical = segAlerts.some((a) => a.level === "critical");
                const hasWarning = segAlerts.some((a) => a.level === "warning");
                const color = hasCritical
                  ? "#dc2626"
                  : pct >= 100
                    ? "#16a34a"
                    : pct > 0
                      ? "#2563eb"
                      : "#94a3b8";
                return { ...seg, tasks: segTasks, pct, alerts: segAlerts, hasCritical, hasWarning, color };
              });

              const safeIdx = Math.min(selectedSegIdx, Math.max(0, segData.length - 1));
              const activeSeg = segData[safeIdx];
              const totalProgress = segData.length
                ? Math.round(segData.reduce((acc, s) => acc + s.pct, 0) / segData.length)
                : 0;

              // 2-рядная змейка трассы (верх: первая половина трассы слева-направо, низ: вторая половина слева-направо)
              const half = Math.ceil(segData.length / 2);
              const topSegs = segData.slice(0, half);
              const botSegs = segData.slice(half);
              const svgW = 1120;
              const padX = 56;
              const trackW = svgW - padX * 2;
              const topY = 105;
              const botY = 265;

              const sectionColors: Record<string, string> = {
                Подготовка: "#3b82f6",
                "Земляные работы": "#f59e0b",
                "Верхнее строение пути": "#10b981",
                "СЦБ и связь": "#8b5cf6",
                "Контроль и приёмка": "#ef4444",
              };

              const updateSegTaskProgress = async (t: Task, nextPct: number) => {
                const clamped = Math.min(100, Math.max(0, nextPct));
                try {
                  const updated = await api(`/projects/${pid}/schedule/tasks/${t.id}/progress`, "POST", {
                    progress_pct: clamped,
                  });
                  applyPlan(updated);
                  setNotice(`${t.code}: выполнение ${clamped}%`);
                } catch (e: any) {
                  setError(e.message);
                }
              };

              return (
                <section className="linear-map-surface">
                  <div className="linear-map-header">
                    <MapIcon size={20} />
                    <div>
                      <h2>Карта участков ж/д трассы · ПК {fmtPk(pkMin)} — ПК {fmtPk(pkMax)}</h2>
                      <p>
                        Интерактивная схема пути с привязкой к пикетажу и процентажем. Общая готовность трассы: <b>{totalProgress}%</b>
                      </p>
                    </div>
                    <div className="map-granularity-switch">
                      {(
                        [
                          ["50m", "По 50 м"],
                          ["100m", "По 100 м"],
                          ["zones", "Зонально"],
                        ] as const
                      ).map(([mode, label]) => (
                        <button
                          key={mode}
                          className={`ksg-button compact ${mapGranularity === mode ? "active-gran" : ""}`}
                          onClick={() => {
                            setMapGranularity(mode);
                            setSelectedSegIdx(0);
                          }}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="linear-map-legend">
                    <span className="legend-chip"><i style={{ background: "#16a34a" }} />Завершён (100%)</span>
                    <span className="legend-chip"><i style={{ background: "#2563eb" }} />В работе (1–99%)</span>
                    <span className="legend-chip"><i style={{ background: "#dc2626" }} />Отставание / Алерт</span>
                    <span className="legend-chip"><i style={{ background: "#94a3b8" }} />Не начат (0%)</span>
                  </div>

                  <div className="linear-map-scroll">
                    <svg viewBox={`0 0 ${svgW} 360`} className="railway-map-svg">
                      <defs>
                        <pattern id="topo-grid" width="40" height="40" patternUnits="userSpaceOnUse">
                          <path d="M 40 0 L 0 0 0 40" fill="none" stroke="#e2e8f0" strokeWidth="0.7" />
                        </pattern>
                      </defs>
                      {/* Топографическая подложка */}
                      <rect width={svgW} height={360} fill="#f8fafc" />
                      <rect width={svgW} height={360} fill="url(#topo-grid)" />
                      {/* Рельеф / лесополоса / ручей */}
                      <path d="M 0 55 Q 240 20 520 50 T 1120 40" fill="none" stroke="#cbd5e1" strokeDasharray="5 5" strokeWidth="1.2" />
                      <path d="M 0 325 Q 320 295 680 330 T 1120 315" fill="none" stroke="#cbd5e1" strokeDasharray="5 5" strokeWidth="1.2" />
                      {/* Водоток у ПК 106 */}
                      <path d="M 650 15 C 670 80, 620 140, 655 200" fill="none" stroke="#bae6fd" strokeWidth="10" strokeLinecap="round" />
                      <text x="670" y="42" fontSize="10" fill="#0284c7" fontWeight="600">Водопропускная труба (ПК 106)</text>
                      {/* Переезд / Путепровод */}
                      <rect x="295" y="210" width="26" height="110" rx="3" fill="#e2e8f0" opacity="0.7" />
                      <text x="308" y="340" textAnchor="middle" fontSize="10" fill="#475569" fontWeight="600">Переезд / Путепровод (ПК 112)</text>
                      {/* Пост ЭЦ */}
                      <rect x="970" y="205" width="54" height="24" rx="4" fill="#ede9fe" stroke="#8b5cf6" />
                      <text x="997" y="221" textAnchor="middle" fontSize="10" fill="#5b21b6" fontWeight="700">Пост ЭЦ</text>

                      {/* Соединительная дуга между верхним и нижним рядом */}
                      {botSegs.length > 0 && (
                        <path
                          d={`M ${padX + trackW} ${topY} C ${svgW - 12} ${topY}, ${svgW - 12} ${(topY + botY) / 2}, ${svgW / 2} ${(topY + botY) / 2} C 12 ${(topY + botY) / 2}, 12 ${botY}, ${padX} ${botY}`}
                          fill="none"
                          stroke="#cbd5e1"
                          strokeWidth="3"
                          strokeDasharray="6 4"
                        />
                      )}

                      {/* Рендер рядов трассы */}
                      {[
                        { list: topSegs, y: topY },
                        { list: botSegs, y: botY },
                      ].map(({ list, y }) => {
                        if (!list.length) return null;
                        const segW = trackW / list.length;
                        return (
                          <g key={y}>
                            {/* Насыпь / балластная призма */}
                            <rect x={padX - 6} y={y - 16} width={trackW + 12} height={32} rx={6} fill="#e2e8f0" />
                            {/* Шпалы */}
                            {Array.from({ length: Math.floor(trackW / 10) }, (_, k) => (
                              <line
                                key={k}
                                x1={padX + k * 10 + 4}
                                x2={padX + k * 10 + 4}
                                y1={y - 11}
                                y2={y + 11}
                                stroke="#64748b"
                                strokeWidth="2"
                              />
                            ))}
                            {/* Сегменты пути */}
                            {list.map((seg, i) => {
                              const x = padX + i * segW;
                              const isSelected = seg.idx === safeIdx;
                              const showLabel = list.length <= 10 || i % 2 === 0;
                              return (
                                <g
                                  key={seg.idx}
                                  onClick={() => setSelectedSegIdx(seg.idx)}
                                  style={{ cursor: "pointer" }}
                                >
                                  {/* Полоса статуса участка */}
                                  <rect
                                    x={x + 1}
                                    y={y - 15}
                                    width={Math.max(4, segW - 2)}
                                    height={30}
                                    rx={4}
                                    fill={seg.color}
                                    opacity={isSelected ? 0.88 : 0.62}
                                    stroke={isSelected ? "#0f172a" : "#ffffff"}
                                    strokeWidth={isSelected ? 2.5 : 1}
                                  />
                                  {/* Рельсы поверх */}
                                  <line x1={x} x2={x + segW} y1={y - 5} y2={y - 5} stroke="#ffffff" strokeWidth="1.5" opacity="0.85" />
                                  <line x1={x} x2={x + segW} y1={y + 5} y2={y + 5} stroke="#ffffff" strokeWidth="1.5" opacity="0.85" />
                                  {/* Процентаж на участке */}
                                  {segW >= 24 && (
                                    <text
                                      x={x + segW / 2}
                                      y={y + 3}
                                      textAnchor="middle"
                                      fontSize={segW > 45 ? 11 : 9}
                                      fontWeight="700"
                                      fill="#ffffff"
                                    >
                                      {seg.pct}%
                                    </text>
                                  )}
                                  {/* Пикетный столбик */}
                                  {showLabel && (
                                    <text
                                      x={x + 2}
                                      y={y - 22}
                                      fontSize="9"
                                      fill={isSelected ? "#0f172a" : "#475569"}
                                      fontWeight={isSelected ? 700 : 500}
                                    >
                                      {fmtPk(seg.start)}
                                    </text>
                                  )}
                                  {/* Индикатор алерта */}
                                  {seg.hasCritical && (
                                    <circle cx={x + segW - 6} cy={y - 14} r={5} fill="#dc2626" stroke="#ffffff" strokeWidth="1.5" />
                                  )}
                                </g>
                              );
                            })}
                          </g>
                        );
                      })}
                    </svg>
                  </div>

                  {/* Детали выбранного участка и его локальный график работ */}
                  {activeSeg && (
                    <div className="segment-detail-panel">
                      <div className="segment-detail-head">
                        <div>
                          <h3>{activeSeg.label} <small>({activeSeg.sub})</small></h3>
                          <span>Работ на участке: <b>{activeSeg.tasks.length}</b> · Готовность участка: <b style={{ color: activeSeg.color }}>{activeSeg.pct}%</b></span>
                        </div>
                        {activeSeg.alerts.length > 0 && (
                          <span className="alert-counter critical">
                            <TriangleAlert size={13} /> {activeSeg.alerts.length} алертов на участке
                          </span>
                        )}
                      </div>
                      <table className="snap-table">
                        <thead>
                          <tr>
                            <th>Код</th>
                            <th>Работа</th>
                            <th>Раздел</th>
                            <th>Границы ПК</th>
                            <th>Сроки</th>
                            <th>Прогресс на участке</th>
                            <th />
                          </tr>
                        </thead>
                        <tbody>
                          {activeSeg.tasks.map((t) => (
                            <tr key={t.id}>
                              <td><b>{t.code}</b></td>
                              <td>{t.title}</td>
                              <td>
                                <span className="legend-chip" style={{ padding: "2px 8px", fontSize: 11 }}>
                                  <i style={{ background: sectionColors[t.section] || "#64748b" }} />
                                  {t.section}
                                </span>
                              </td>
                              <td>{fmtPk(t.pk_start || pkMin)}–{fmtPk(t.pk_end || pkMax)}</td>
                              <td>{dateLabel(t.start_date)} — {dateLabel(t.end_date)}</td>
                              <td>
                                <span className="snap-progress-bar">
                                  <span style={{ width: `${t.progress_pct || 0}%` }} />
                                </span>
                                <b>{t.progress_pct || 0}%</b>
                              </td>
                              <td className="seg-actions">
                                {editable && !persistedSchedule && t.progress_pct < 100 && (
                                  <button
                                    className="ksg-button compact"
                                    onClick={() => void updateSegTaskProgress(t, (t.progress_pct || 0) + 10)}
                                    title="Добавить +10% выполнения"
                                  >
                                    +10%
                                  </button>
                                )}
                                <button
                                  className="ksg-link"
                                  onClick={() => selectTask(t, true)}
                                >
                                  Открыть
                                </button>
                              </td>
                            </tr>
                          ))}
                          {activeSeg.tasks.length === 0 && (
                            <tr>
                              <td colSpan={7} style={{ textAlign: "center", color: "#64748b" }}>
                                На этом участке нет назначенных работ
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              );
            })()}

            {/* ═══════════ АЛЕРТЫ ═══════════ */}
            {view === "alerts" && (() => {
              if (serverCapabilities?.alerts === false) {
                return <section className="ksg-empty">Серверный расчёт оповещений пока не подключён.</section>;
              }
              const alerts: Alert[] = plan.alerts || [];
              const criticalAlerts = alerts.filter(a => a.level === 'critical');
              const warningAlerts = alerts.filter(a => a.level === 'warning');
              const infoAlerts = alerts.filter(a => a.level === 'info');
              return (
                <section className="alerts-page">
                  <div className="alerts-header">
                    <Bell size={20} />
                    <div>
                      <h2>Центр оповещений</h2>
                      <p>Автоматические уведомления о просрочках, отставании и расхождениях объёмов</p>
                      {alertMeta && <p>Проверено на {alertMeta.evaluated_on} ({alertMeta.timezone}). Оценка отставания: равномерный план по календарным дням, порог {alertMeta.delay_threshold_pp} п.п. Это не утверждённый суточный план.</p>}
                    </div>
                    <div className="alerts-summary">
                      {criticalAlerts.length > 0 && (
                        <span className="alert-counter critical">{criticalAlerts.length} критических</span>
                      )}
                      {warningAlerts.length > 0 && (
                        <span className="alert-counter warning">{warningAlerts.length} предупреждений</span>
                      )}
                      {alerts.length === 0 && (
                        <span className="alert-counter ok">Нет активных оповещений</span>
                      )}
                    </div>
                  </div>
                  <div className="alerts-list">
                    {alerts.length === 0 && (
                      <div className="ksg-empty">
                        <Check size={24} />
                        <span>По действующим правилам проверки нарушений не обнаружено.</span>
                      </div>
                    )}
                    {alerts.map(a => (
                      <div key={a.id} className={`alert-card alert-${a.level}`}>
                        <div className="alert-icon">
                          {a.level === 'critical' ? <TriangleAlert size={20} /> :
                           a.level === 'warning' ? <Bell size={18} /> : <Activity size={18} />}
                        </div>
                        <div className="alert-body">
                          <div className="alert-level">{a.level === 'critical' ? 'КРИТИЧНО' : a.level === 'warning' ? 'ПРЕДУПРЕЖДЕНИЕ' : 'ИНФОРМАЦИЯ'} · {a.kind}</div>
                          <div className="alert-message">{a.message}</div>
                          <div className="alert-meta">
                            Работа: <b>{byId.get(a.task_id)?.code || '—'}</b> · {alertMeta ? `Расчёт на ${alertMeta.evaluated_on}` : a.created_at}
                          </div>
                        </div>
                        <button className="ksg-button compact" onClick={() => {
                          const t = byId.get(a.task_id);
                          if (t) { selectTask(t, true); setView("gantt"); }
                        }}>
                          Перейти
                        </button>
                      </div>
                    ))}
                  </div>
                </section>
              );
            })()}

            {/* ═══════════ ПЛЕЙБЭК ═══════════ */}
            {view === "playback" && (() => {
              if (serverCapabilities?.playback === false) {
                return <section className="ksg-empty">Плейбэк графика пока не подключён к FastAPI. Запись и выгрузка событий доступны в чёрном ящике.</section>;
              }
              const viewSnapshot = async (sid: string) => {
                try {
                  const snap = await api(`/projects/${pid}/playback/snapshots/${sid}`);
                  setActiveSnap(snap);
                } catch {}
              };
              const autoPlay = () => {
                if (snapshots.length < 2) return;
                clearInterval(playRef.current);
                setPlaying(true);
                let idx = 0;
                playRef.current = setInterval(async () => {
                  if (idx >= snapshots.length) {
                    clearInterval(playRef.current);
                    setPlaying(false);
                    return;
                  }
                  await viewSnapshot(snapshots[idx].id);
                  idx++;
                }, 1500);
              };
              return (
                <section className="playback-page">
                  <div className="playback-header">
                    <History size={20} />
                    <div>
                      <h2>Плейбэк изменений графика</h2>
                      <p>Воспроизведение истории изменений. Каждое действие создаёт снимок состояния всех работ.</p>
                    </div>
                    <div className="playback-controls">
                      <button className="ksg-button" onClick={loadSnapshots}><RefreshCw size={15} /> Обновить</button>
                      <button className="ksg-primary" onClick={autoPlay} disabled={playing || snapshots.length < 2}>
                        <Play size={15} /> {playing ? 'Воспроизведение…' : 'Воспроизвести'}
                      </button>
                    </div>
                  </div>
                  <div className="playback-timeline">
                    {snapshots.map((s, i) => (
                      <button key={s.id} className={`snap-dot ${activeSnap?.id === s.id ? 'active' : ''}`}
                        title={`${s.action} · ${new Date(s.timestamp * 1000).toLocaleTimeString('ru-RU')}`}
                        onClick={() => viewSnapshot(s.id)}>
                        <span className="snap-idx">{i + 1}</span>
                      </button>
                    ))}
                    {snapshots.length === 0 && <span className="ksg-empty">Снимков пока нет — начните работать с графиком</span>}
                  </div>
                  {activeSnap && (
                    <div className="playback-snapshot">
                      <div className="snap-meta">
                        <b>Снимок #{activeSnap.id}</b> · {activeSnap.action} · {new Date(activeSnap.timestamp * 1000).toLocaleString('ru-RU')}
                      </div>
                      <table className="snap-table">
                        <thead>
                          <tr><th>Код</th><th>Работа</th><th>ПК</th><th>Начало</th><th>Дней</th><th>Прогресс</th></tr>
                        </thead>
                        <tbody>
                          {(activeSnap.tasks || []).map((t: any) => (
                            <tr key={t.id}>
                              <td><b>{t.code}</b></td>
                              <td>{t.title}</td>
                              <td>{((t.pk_start||0)/100).toFixed(0)}–{((t.pk_end||0)/100).toFixed(0)}</td>
                              <td>{t.start_date}</td>
                              <td>{t.duration_days}</td>
                              <td>
                                <span className="snap-progress-bar">
                                  <span style={{width: `${t.progress_pct || 0}%`}} />
                                </span>
                                {t.progress_pct || 0}%
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              );
            })()}

            {/* ═══════════ МОДУЛИ ═══════════ */}
            {view === "modules" && (() => {
              if (serverCapabilities?.modules === false) {
                return <section className="ksg-empty">Управление модулями пока не подключено к FastAPI.</section>;
              }
              const mods: ProjectModule[] = plan.modules || [];
              const toggleModule = async (modId: string) => {
                try {
                  await api(`/projects/${pid}/modules/${modId}/toggle`, "POST");
                  const data = await api(`/projects/${pid}/schedule`);
                  applyPlan(data);
                } catch (e: any) { setError(e.message); }
              };
              const kindIcons: Record<string, any> = {
                ksg: CalendarDays, cv: Activity, gnss: MapIcon,
                telemetry: Square, reports: Download, custom: Plug,
              };
              return (
                <section className="modules-page">
                  <div className="modules-header">
                    <Plug size={20} />
                    <div>
                      <h2>Модули КСГ-платформы</h2>
                      <p>Подключаемые модули ERP-системы стройконтроля. Включайте и отключайте функциональные блоки без остановки ядра.</p>
                    </div>
                  </div>
                  <div className="modules-grid">
                    {mods.map(m => {
                      const Icon = kindIcons[m.kind] || Plug;
                      return (
                        <div key={m.id} className={`module-card ${m.enabled ? 'enabled' : 'disabled'}`}>
                          <div className="module-icon"><Icon size={28} /></div>
                          <div className="module-info">
                            <h3>{m.name}</h3>
                            <span className={`module-status status-${m.status}`}>
                              {m.status === 'active' ? '● Активен' : m.status === 'error' ? '● Ошибка' : '○ Ожидание'}
                            </span>
                            <span className="module-kind">{m.kind.toUpperCase()}</span>
                          </div>
                          <button className={`module-toggle ${m.enabled ? 'on' : 'off'}`}
                            onClick={() => toggleModule(m.id)}>
                            {m.enabled ? 'Отключить' : 'Подключить'}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                  <div className="modules-footer">
                    <Layers size={15} />
                    <span>Модульная архитектура позволяет подключать CV, GNSS, телеметрию и отчётность к единому ядру КСГ без изменения кода.</span>
                  </div>
                </section>
              );
            })()}

            {view === "recorder" && (
              <section className="recorder-page">
                <div className="recorder-intro">
                  <span className="blackbox-icon">
                    <Square size={22} />
                  </span>
                  <div>
                    <h2>Чёрный ящик</h2>
                    <p>
                      Сессии пользователя: контекст → действие → результат.
                      Изменения графика сохраняются со снимками до и после.
                    </p>
                  </div>
                  <div className="recording-count">
                    <b>{eventCount}</b>
                    <span>событий в сессии</span>
                  </div>
                </div>
                <div className="recorder-tools">
                  <label>
                    Сессия
                    <select
                      name="session"
                      value={traceId}
                      onChange={(e) => {
                        setTraceId(e.target.value);
                        void loadRecordings(e.target.value);
                      }}
                    >
                      {sessions.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.mode === "api" ? "API" : s.mode === "human" ? "Пользователь" : "Архив"}{" "}
                          · {new Date(s.created_at).toLocaleString("ru-RU")} ·{" "}
                          {s.id.slice(0, 8)} · {s.event_count} событий
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    className="ksg-button"
                    onClick={() => void loadRecordings()}
                  >
                    <RefreshCw size={15} />
                    Обновить
                  </button>
                  <button
                    className="ksg-primary"
                    onClick={() => void exportTrace()}
                    disabled={!traceId}
                  >
                    <Download size={15} />
                    Выгрузить JSONL
                  </button>
                </div>
                <div className="recording-explainer">
                  <ShieldCheck size={18} />
                  <p>
                    Записываются действия только внутри КСГ: создание и правка
                    работ, перенос полос, изменение связей, поиск, масштаб и
                    прокрутка. Пароли и действия в других приложениях не
                    собираются.
                  </p>
                </div>
                <div className="trace-table-scroll">
                  <table className="trace-table">
                    <thead>
                      <tr>
                        <th>№</th>
                        <th>Время</th>
                        <th>Событие</th>
                        <th>Источник</th>
                        <th>Действие / результат</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {events.map((e) => (
                        <tr key={e.id}>
                          <td>{e.origin === "client" ? e.client_seq : "—"}</td>
                          <td>
                            {new Date(
                              e.client_at || e.received_at,
                            ).toLocaleTimeString("ru-RU")}
                          </td>
                          <td>
                            <b>{names[e.kind] || e.kind}</b>
                            <small>{e.kind}</small>
                          </td>
                          <td>
                            <span className={`origin ${e.origin}`}>
                              {e.origin === "server" ? "Сервер" : "Интерфейс"}
                            </span>
                          </td>
                          <td>
                            {e.payload.code ||
                              e.payload.target ||
                              e.payload.kind ||
                              e.payload.operation ||
                              e.payload.field ||
                              e.result.error ||
                              "—"}
                            {e.result.ok === true && (
                              <span className="success-word"> · успешно</span>
                            )}
                          </td>
                          <td>
                            <button
                              className="ksg-link"
                              onClick={() => setDetail(e)}
                            >
                              Открыть
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!events.length && (
                    <div className="ksg-empty">
                      События появятся после отправки очереди.
                    </div>
                  )}
                </div>
                <div className="trace-foot">
                  <span>
                    Показано {events.length} из {eventCount}. В выгрузку входят
                    все события выбранной сессии.
                  </span>
                  <span>Формат: aksg.behavior.v1</span>
                </div>
                <p className="training-note">
                  Это запись поведения для последующей подготовки обучающих
                  примеров. Обучение модели на этом этапе не запускается.
                </p>
              </section>
            )}
          </>
        )}
      </main>
      {editor && (
        <aside className="task-editor" data-editor="true">
          <div className="editor-heading">
            <div>
              <span className="eyebrow">РАБОТА В ГРАФИКЕ</span>
              <h2>{editor.id ? `Работа ${editor.code}` : "Новая работа"}</h2>
            </div>
            <button
              className="ksg-icon"
              aria-label="Закрыть карточку"
              onClick={() => setEditor(null)}
              disabled={busy}
            >
              <X size={18} />
            </button>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const original = editor.id ? byId.get(editor.id) : undefined;
              void mutate(
                original ? "task.update" : "task.create",
                `/schedule/tasks${original ? "/" + original.id : ""}`,
                original ? "PUT" : "POST",
                {
                  code: editor.code,
                  title: editor.title,
                  start_date: editor.start_date,
                  duration_days: Number(editor.duration_days),
                  predecessor_ids: editor.predecessor_ids,
                  version: editor.version,
                  ...(!persistedSchedule ? {
                    section: editor.section || "Прочие",
                    pk_start: Number(editor.pk_start ?? 10000),
                    pk_end: Number(editor.pk_end ?? 10100),
                    progress_pct: Number(editor.progress_pct ?? 0),
                    unit: editor.unit || "м",
                    volume: Number(editor.volume ?? 0),
                  } : detailsEditable ? {
                    section: editor.section,
                    unit: editor.unit,
                    volume: Number(editor.volume),
                    axis_id: editor.axis_id || null,
                    pk_start: editor.axis_id ? Number(editor.pk_start) : null,
                    pk_end: editor.axis_id ? Number(editor.pk_end) : null,
                  } : {}),
                },
                original,
              );
            }}
          >
            <label>
              Название
              <input
                name="title"
                value={editor.title}
                onChange={(e) =>
                  setEditor({ ...editor, title: e.target.value })
                }
                required
                maxLength={250}
                placeholder="Например, укладка рельсошпальной решётки"
                disabled={!editable}
              />
            </label>
            <div className="editor-grid">
              <label>
                Код
                <input
                  name="code"
                  value={editor.code}
                  onChange={(e) =>
                    setEditor({ ...editor, code: e.target.value })
                  }
                  required
                  maxLength={40}
                  disabled={!editable}
                />
              </label>
              <label>
                Длительность, дней
                <input
                  name="duration_days"
                  type="number"
                  min={1}
                  max={3650}
                  step={1}
                  value={editor.duration_days}
                  onChange={(e) =>
                    setEditor({ ...editor, duration_days: e.target.value })
                  }
                  required
                  disabled={!editable}
                />
              </label>
            </div>
            <label>
              Начало
              <input
                name="start_date"
                type="date"
                value={editor.start_date}
                onChange={(e) =>
                  setEditor({ ...editor, start_date: e.target.value })
                }
                required
                disabled={!editable}
              />
            </label>
            <div className="end-preview">
              <CalendarDays size={15} />
              <span>Окончание</span>
              <b>
                {editor.start_date && Number(editor.duration_days) > 0
                  ? dateLabel(
                      shift(
                        editor.start_date,
                        Number(editor.duration_days) - 1,
                      ),
                    )
                  : "—"}
              </b>
            </div>
            <label>Предшествующие работы</label>
            {persistedSchedule && <p className="editor-help">{detailsEditable ? "Процент выполнения рассчитывается по принятому факту. Изменение факта — в стройконтроле." : "Дополнительные атрибуты доступны только для просмотра."}</p>}
            <div className="editor-grid">
              <label>
                Секция
                {persistedSchedule ? <input
                  name="section" value={editor.section ?? ""} maxLength={200} required
                  onChange={(e) => setEditor({ ...editor, section: e.target.value })}
                  disabled={!editable || !detailsEditable}
                /> : <select
                  name="section"
                  value={editor.section || "Прочие"}
                  onChange={(e) =>
                    setEditor({ ...editor, section: e.target.value })
                  }
                  disabled={!editable || persistedSchedule}
                >
                  {["Подготовка", "Земляные работы", "Верхнее строение пути", "СЦБ и связь", "Контроль и приёмка", "Прочие"].map(s => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>}
              </label>
              <label>
                Прогресс, %
                <input
                  name="progress_pct"
                  type="number"
                  min={0}
                  max={100}
                  step="any"
                  value={editor.progress_pct ?? (persistedSchedule ? "" : 0)}
                  onChange={(e) =>
                    setEditor({ ...editor, progress_pct: e.target.value })
                  }
                  disabled={!editable || persistedSchedule}
                />
              </label>
            </div>
            {persistedSchedule && <label>
              Железнодорожная ось
              <select name="axis_id" value={editor.axis_id ?? ""} disabled={!editable || !detailsEditable}
                onChange={(e) => {
                  const axis = axes.find(a => a.id === e.target.value);
                  setEditor({ ...editor, axis_id: axis?.id ?? null, pk_start: axis?.start_m ?? null, pk_end: axis?.end_m ?? null });
                }}>
                <option value="">Нелинейная работа</option>
                {axes.map(a => <option key={a.id} value={a.id}>{a.name} · путь {a.path}</option>)}
              </select>
            </label>}
            <div className="editor-grid">
              <label>
                ПК начала
                <input
                  name="pk_start"
                  type="number"
                  min={0}
                  step={1}
                  value={editor.pk_start ?? (persistedSchedule ? "" : 10000)}
                  onChange={(e) =>
                    setEditor({ ...editor, pk_start: e.target.value })
                  }
                  required={detailsEditable && !!editor.axis_id}
                  disabled={!editable || (persistedSchedule && (!detailsEditable || !editor.axis_id))}
                />
              </label>
              <label>
                ПК конца
                <input
                  name="pk_end"
                  type="number"
                  min={0}
                  step={1}
                  value={editor.pk_end ?? (persistedSchedule ? "" : 10100)}
                  onChange={(e) =>
                    setEditor({ ...editor, pk_end: e.target.value })
                  }
                  required={detailsEditable && !!editor.axis_id}
                  disabled={!editable || (persistedSchedule && (!detailsEditable || !editor.axis_id))}
                />
              </label>
            </div>
            <div className="editor-grid">
              <label>
                Ед. измерения
                {persistedSchedule ? <select name="unit" value={editor.unit ?? "шт"}
                  onChange={(e) => setEditor({ ...editor, unit: e.target.value })} disabled={!editable || !detailsEditable}>
                  {["м", "м²", "м³", "шт", "т"].map(u => <option key={u} value={u}>{u}</option>)}
                </select> : <input
                  name="unit"
                  value={editor.unit ?? "м"}
                  onChange={(e) =>
                    setEditor({ ...editor, unit: e.target.value })
                  }
                  disabled={!editable || persistedSchedule}
                  maxLength={10}
                />}
              </label>
              <label>
                Плановый объём
                <input
                  name="volume"
                  type="number"
                  min={persistedSchedule ? 0.001 : 0}
                  step={0.001}
                  required={detailsEditable}
                  value={editor.volume ?? 0}
                  onChange={(e) =>
                    setEditor({ ...editor, volume: e.target.value })
                  }
                  disabled={!editable || (persistedSchedule && !detailsEditable)}
                />
              </label>
            </div>
            <div className="predecessor-list">
              {tasks
                .filter((t) => t.id !== editor.id)
                .map((t) => (
                  <label className="predecessor" key={t.id}>
                    <input
                      name="predecessor"
                      type="checkbox"
                      checked={editor.predecessor_ids.includes(t.id)}
                      disabled={!editable}
                      onChange={(e) =>
                        setEditor({
                          ...editor,
                          predecessor_ids: e.target.checked
                            ? [...editor.predecessor_ids, t.id]
                            : editor.predecessor_ids.filter(
                                (p: string) => p !== t.id,
                              ),
                        })
                      }
                    />
                    <b>{t.code}</b>
                    <span>{t.title}</span>
                  </label>
                ))}
              {tasks.filter((t) => t.id !== editor.id).length === 0 && (
                <small>Других работ пока нет</small>
              )}
            </div>
            {editable && (
              <>
                <button
                  className="ksg-primary full"
                  disabled={busy || !recordStatus.ready}
                >
                  <Check size={15} />
                  {busy ? "Сохраняем…" : "Сохранить работу"}
                </button>
                {editor.id && (
                  <button
                    type="button"
                    className="archive-task"
                    disabled={busy}
                    onClick={() =>
                      void mutate(
                        "task.archive",
                        `/schedule/tasks/${editor.id}/archive`,
                        "POST",
                        { version: editor.version },
                      )
                    }
                  >
                    Убрать из графика
                  </button>
                )}
              </>
            )}
            <p className="editor-help">
              Связь «окончание → начало». Сроки считаются в календарных днях.
              Все изменения записываются.
            </p>
          </form>
        </aside>
      )}
      {popup && (
        <div
          className="planner-modal-shade"
          onClick={(e) =>
            e.target === e.currentTarget && !busy && setPopup(null)
          }
        >
          <section
            className="planner-modal"
            role="dialog"
            aria-modal="true"
            data-editor="true"
          >
            <div className="editor-heading">
              <h2>
                {popup.kind === "link"
                  ? "Связать работы"
                  : popup.kind === "calculate"
                    ? "Рассчитать график по связям"
                    : popup.kind === "module"
                      ? "Новый модуль КСГ"
                      : "Новый график"}
              </h2>
              <button
                className="ksg-icon"
                aria-label="Закрыть окно"
                onClick={() => setPopup(null)}
                disabled={busy}
              >
                <X size={18} />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (popup.kind === "link") {
                  const t = byId.get(popup.to);
                  if (!t) return;
                  if (t.predecessor_ids.includes(popup.from)) {
                    setError("Такая связь уже есть");
                    return;
                  }
                  void mutate(
                    "dependency.edit",
                    `/schedule/tasks/${t.id}`,
                    "PUT",
                    {
                      ...inputTask(t),
                      predecessor_ids: [...t.predecessor_ids, popup.from],
                    },
                    t,
                  );
                } else if (popup.kind === "calculate") {
                  void mutate(
                    "schedule.recalculate",
                    "/schedule/recalculate",
                    "POST",
                    {
                      start_date: popup.start_date,
                      versions: Object.fromEntries(
                        tasks.map((t) => [t.id, t.version]),
                      ),
                    },
                  );
                } else if (popup.kind === "module") {
                  setBusy(true);
                  const mode = popup.source_mode || "url";
                  const descParts = [
                    mode === "file"
                      ? `Файл: ${popup.file_name || "manifest.json"}`
                      : mode === "catalog"
                        ? `Модификация: ${popup.catalog_id || popup.name}`
                        : `Связь: ${popup.endpoint || "не указана"} (${popup.protocol || "REST"})`,
                    popup.description,
                  ].filter(Boolean);
                  api(`/projects/${pid}/modules`, "POST", {
                    name: popup.name,
                    kind: popup.module_kind || "custom",
                    description: descParts.join(" · "),
                    config: {
                      source_mode: mode,
                      endpoint: popup.endpoint || "",
                      protocol: popup.protocol || "REST",
                      file_name: popup.file_name || "",
                    },
                  })
                    .then(() => api(`/projects/${pid}/schedule`))
                    .then((data) => {
                      applyPlan(data);
                      setPopup(null);
                      setView("modules");
                      setNotice("Модуль установлен и подключён");
                    })
                    .catch((err) => setError((err as Error).message))
                    .finally(() => setBusy(false));
                } else {
                  void mutate(
                    "project.create",
                    "/schedule/new-project",
                    "POST",
                    { name: popup.name, start_date: popup.start_date },
                  ).then((p) => {
                    if (p) {
                      setProjects((old) => [...old, p]);
                      setPid(p.id);
                      setView("gantt");
                    }
                  });
                }
              }}
            >
              {popup.kind === "link" ? (
                <>
                  <label>
                    Предшественник
                    <select
                      name="from"
                      value={popup.from}
                      onChange={(e) =>
                        setPopup({ ...popup, from: e.target.value })
                      }
                    >
                      {tasks.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.code} · {t.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  <div className="link-description">
                    <ArrowRight size={18} /> После окончания этой работы
                    начинается следующая
                  </div>
                  <label>
                    Следующая работа
                    <select
                      name="to"
                      value={popup.to}
                      onChange={(e) =>
                        setPopup({ ...popup, to: e.target.value })
                      }
                    >
                      {tasks.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.code} · {t.title}
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              ) : popup.kind === "module" ? (
                <>
                  <label>
                    Способ установки / модификации
                    <select
                      name="source_mode"
                      value={popup.source_mode || "url"}
                      onChange={(e) =>
                        setPopup({ ...popup, source_mode: e.target.value })
                      }
                    >
                      <option value="url">Связь по URL / API / RTSP (внешний сервис)</option>
                      <option value="file">Загрузить файл модуля (.json / .zip / .wasm)</option>
                      <option value="catalog">Установить готовую модификацию КСГ</option>
                    </select>
                  </label>

                  {(popup.source_mode || "url") === "catalog" && (
                    <label>
                      Выберите модификацию
                      <select
                        name="catalog_preset"
                        value={popup.catalog_id || ""}
                        onChange={(e) => {
                          const presets: Record<string, { name: string; kind: string; endpoint: string; protocol: string }> = {
                            cameras: { name: "Видеонаблюдение RTSP (Камеры)", kind: "cv", endpoint: "rtsp://cameras.local:554/stream1", protocol: "RTSP" },
                            erp1c: { name: "1С:ERP / Сметы (КС-2, КС-3)", kind: "reports", endpoint: "https://erp.local/api/ksg", protocol: "REST" },
                            bim: { name: "BIM / IFC-модель участка", kind: "custom", endpoint: "https://bim.local/ifc/pk100-120", protocol: "REST" },
                            meteo: { name: "Датчики грунта и погоды (MQTT)", kind: "telemetry", endpoint: "mqtt://sensors.local:1883/track", protocol: "MQTT" },
                          };
                          const p = presets[e.target.value];
                          if (p) {
                            setPopup({
                              ...popup,
                              catalog_id: e.target.value,
                              name: p.name,
                              module_kind: p.kind,
                              endpoint: p.endpoint,
                              protocol: p.protocol,
                            });
                          }
                        }}
                      >
                        <option value="">— Выберите из списка —</option>
                        <option value="cameras">Видеонаблюдение RTSP (Камеры)</option>
                        <option value="erp1c">1С:ERP / Сметы (КС-2, КС-3)</option>
                        <option value="bim">BIM / IFC-модель участка</option>
                        <option value="meteo">Датчики грунта и погоды (MQTT)</option>
                      </select>
                    </label>
                  )}

                  {(popup.source_mode || "url") === "file" && (
                    <label>
                      Файл пакета модуля
                      <input
                        type="file"
                        accept=".json,.zip,.wasm,.js,.py"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (!f) return;
                          const cleanName = f.name.replace(/\.[^.]+$/, "");
                          setPopup({
                            ...popup,
                            file_name: f.name,
                            name: popup.name || cleanName,
                          });
                        }}
                      />
                      {popup.file_name && (
                        <small style={{ color: "#16a34a" }}>
                          Выбран файл: {popup.file_name}
                        </small>
                      )}
                    </label>
                  )}

                  {(popup.source_mode || "url") === "url" && (
                    <>
                      <label>
                        Ссылка / адрес подключения (URL, RTSP, WebSocket)
                        <input
                          name="module_endpoint"
                          placeholder="https://... или rtsp://192.168.1.50:554/stream"
                          value={popup.endpoint || ""}
                          onChange={(e) =>
                            setPopup({ ...popup, endpoint: e.target.value })
                          }
                          required
                        />
                      </label>
                      <label>
                        Протокол связи
                        <select
                          name="module_protocol"
                          value={popup.protocol || "REST"}
                          onChange={(e) =>
                            setPopup({ ...popup, protocol: e.target.value })
                          }
                        >
                          <option value="REST">REST API / JSON</option>
                          <option value="RTSP">RTSP (Видеопоток / Камеры)</option>
                          <option value="WebSocket">WebSocket (Онлайн-события)</option>
                          <option value="MQTT">MQTT (Телеметрия / Датчики)</option>
                          <option value="Webhook">Webhook (Входящие уведомления)</option>
                        </select>
                      </label>
                    </>
                  )}

                  <label>
                    Название модуля
                    <input
                      name="module_name"
                      placeholder="Например, Камеры ПК 105–110"
                      value={popup.name}
                      onChange={(e) =>
                        setPopup({ ...popup, name: e.target.value })
                      }
                      required
                    />
                  </label>
                  <label>
                    Категория модуля
                    <select
                      name="module_kind"
                      value={popup.module_kind || "custom"}
                      onChange={(e) =>
                        setPopup({ ...popup, module_kind: e.target.value })
                      }
                    >
                      <option value="cv">Компьютерное зрение / Камеры (CV)</option>
                      <option value="gnss">GNSS-трекинг техники</option>
                      <option value="telemetry">Телеметрия и датчики</option>
                      <option value="reports">Отчётность и акты (КС-2/КС-3)</option>
                      <option value="custom">Пользовательская модификация / ERP</option>
                    </select>
                  </label>
                  <label>
                    Комментарий / ключ доступа (опционально)
                    <input
                      name="module_desc"
                      placeholder="Токен, порт или заметка"
                      value={popup.description || ""}
                      onChange={(e) =>
                        setPopup({ ...popup, description: e.target.value })
                      }
                    />
                  </label>
                </>
              ) : (
                <>
                  {popup.kind === "project" && (
                    <label>
                      Название графика
                      <input
                        name="project_name"
                        value={popup.name}
                        onChange={(e) =>
                          setPopup({ ...popup, name: e.target.value })
                        }
                        required
                      />
                    </label>
                  )}
                  <label>
                    Начало графика
                    <input
                      name="project_start"
                      type="date"
                      value={popup.start_date}
                      onChange={(e) =>
                        setPopup({ ...popup, start_date: e.target.value })
                      }
                      required
                    />
                  </label>
                  {popup.kind === "calculate" && (
                    <p>
                      Работы будут перенесены на ранние даты с учётом
                      предшественников. Длительности сохранятся. Изменения до и
                      после попадут в запись сессии.
                    </p>
                  )}
                </>
              )}
              {error && <div className="ksg-error">{error}</div>}
              <button
                className="ksg-primary full"
                disabled={busy || !recordStatus.ready}
              >
                {busy
                  ? "Сохраняем…"
                  : popup.kind === "link"
                    ? "Создать связь"
                    : popup.kind === "calculate"
                      ? "Рассчитать сроки"
                      : popup.kind === "module"
                        ? "Подключить модуль"
                        : "Создать график"}
              </button>
            </form>
          </section>
        </div>
      )}
      {detail && (
        <div className="planner-modal-shade">
          <section
            className="planner-modal trace-detail"
            role="dialog"
            aria-modal="true"
            data-editor="true"
          >
            <div className="editor-heading">
              <div>
                <h2>{names[detail.kind] || detail.kind}</h2>
                <small>
                  {detail.origin === "server"
                    ? "Подтверждено сервером"
                    : "Событие интерфейса"}{" "}
                  · {detail.id}
                </small>
              </div>
              <button
                className="ksg-icon"
                aria-label="Закрыть событие"
                onClick={() => setDetail(null)}
              >
                <X size={18} />
              </button>
            </div>
            <div className="trace-block">
              <h3>Контекст и действие</h3>
              <pre>
                {JSON.stringify(
                  {
                    observation: detail.observation,
                    action: detail.payload,
                    result: detail.result,
                    action_id: detail.action_id,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>
            {detail.before && (
              <div className="snapshot-grid">
                <div>
                  <h3>График до</h3>
                  <pre>{JSON.stringify(detail.before, null, 2)}</pre>
                </div>
                <div>
                  <h3>График после</h3>
                  <pre>{JSON.stringify(detail.after, null, 2)}</pre>
                </div>
              </div>
            )}
          </section>
        </div>
      )}
      {notice && (
        <div className="ksg-toast" role="status">
          <Check size={17} />
          {notice}
        </div>
      )}
    </div>
  );
}

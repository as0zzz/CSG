import { FormEvent, useEffect, useState } from "react";
import { Archive, GitCompare, Plus, Unlink } from "lucide-react";
import { api, graphPath } from "./api";

type Props = { projectId: string; graphId: string | null; editable: boolean; onChanged: () => Promise<void> };
type Baseline = { id: string; name: string; source_name: string; slot: number | null; version: number; work_count: number };
type Graph = { id: string | null; code: string; name: string; archived_at: string | null };
type Difference = {
  work_id: string | null; baseline_work_id: string | null; code: string; title: string;
  status: "matched" | "added" | "removed"; baseline_start: string | null; baseline_finish: string | null;
  forecast_start: string | null; forecast_finish: string | null; actual_start: string | null; actual_finish: string | null;
  start_delta: number | null; finish_delta: number | null; baseline_budget: number | null;
  current_budget: number | null; budget_delta: number | null;
};
type Draft = { name: string; source: string; attach: boolean; slot: string };
const currency = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB" });
const displayDate = (value: string) => new Date(`${value}T00:00:00Z`).toLocaleDateString("ru-RU", { timeZone: "UTC" });
const displayBudget = (value: number | null) => value === null ? "—" : currency.format(value);
const displayDelta = (value: number | null) => value === null ? "—" : `${value > 0 ? "+" : ""}${value}`;

function range(first: string | null, last: string | null) {
  if (!first && !last) return "—";
  if (!first || !last || first === last) return displayDate((first ?? last)!);
  return `${displayDate(first)} – ${displayDate(last)}`;
}

export default function Baselines({ projectId, graphId, editable, onChanged }: Props) {
  const [rows, setRows] = useState<Baseline[] | null>(null);
  const [graphs, setGraphs] = useState<Graph[]>([]);
  const [revision, setRevision] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [comparison, setComparison] = useState<Difference[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [removal, setRemoval] = useState<{ row: Baseline; archive: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/projects/${projectId}/baselines`;

  useEffect(() => {
    let active = true;
    api(graphPath(path, graphId)).then((items: Baseline[]) => { if (active) setRows(items); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [path, graphId, revision]);

  useEffect(() => {
    if (!draft || graphs.length) return;
    let active = true;
    api(`/projects/${projectId}/schedule-registry`).then((items: Graph[]) => {
      if (active) setGraphs(items.filter((item) => !item.archived_at && item.id !== graphId));
    }).catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [!!draft, projectId, graphId, graphs.length]);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    api(graphPath(`${path}/${selected}/compare`, graphId)).then((items: Difference[]) => {
      if (active) setComparison(items);
    }).catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [selected, path, graphId, revision]);

  async function save(suffix: string, method: string, values: unknown, removed?: string) {
    if (busy) return;
    setBusy(true); setError("");
    try {
      await api(graphPath(path + suffix, graphId), method, values);
      setDraft(null); setRemoval(null); setGraphs([]);
      if (selected === removed) { setSelected(null); setComparison(null); }
      setRevision((value) => value + 1);
      await onChanged();
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    void save("", "POST", { name: draft.name, source: draft.source || null, attach_original: draft.attach,
      slot: draft.slot ? Number(draft.slot) : null });
  }

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Базовые планы</h2>
        {editable && <button className="ksg-primary" disabled={busy} onClick={() => {
          setError(""); setRemoval(null);
          setDraft({ name: "", source: "", attach: false, slot: rows?.some((row) => row.slot === 1) ? "" : "1" });
        }}><Plus size={16} /> Создать базовый план</button>}
      </div>
      {error && <p role="alert">{error}</p>}
      {draft && <form className="registry-form" onSubmit={submit}>
        <h3>Новый базовый план</h3>
        <label>Название <input required maxLength={200} value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
        <label>Источник
          <select value={draft.source} onChange={(e) => setDraft({ ...draft, source: e.target.value, attach: false })}>
            <option value="">Текущий график</option>
            {graphs.map((graph) => <option key={graph.id ?? "primary"} value={graph.id ?? "primary"}>{graph.code} · {graph.name}</option>)}
          </select>
        </label>
        <label>Слот сравнения
          <select value={draft.slot} onChange={(e) => setDraft({ ...draft, slot: e.target.value })}>
            <option value="">Без назначения</option>
            {[1, 2, 3].map((slot) => <option key={slot} value={slot}>БП-{slot}</option>)}
          </select>
        </label>
        {draft.source && draft.source !== "primary" && <label className="registry-checkbox">
          <input type="checkbox" checked={draft.attach} onChange={(e) => setDraft({ ...draft, attach: e.target.checked })} />
          Прикрепить исходный график и перенести его из реестра
        </label>}
        <div className="registry-actions">
          <button type="submit" className="ksg-primary" disabled={busy}>Зафиксировать</button>
          <button type="button" className="ksg-button" disabled={busy} onClick={() => setDraft(null)}>Отмена</button>
        </div>
      </form>}
      {removal && <div className="registry-form">
        <h3>{removal.archive ? "Архивировать" : "Открепить"} «{removal.row.name}»?</h3>
        <div className="registry-actions">
          <button className="ksg-primary" disabled={busy} onClick={() => void save(
            `/${removal.row.id}/detach`, "POST", { version: removal.row.version, archive_graph: removal.archive }, removal.row.id,
          )}>{removal.archive ? "В архив" : "Вернуть график в реестр"}</button>
          <button className="ksg-button" disabled={busy} onClick={() => setRemoval(null)}>Отмена</button>
        </div>
      </div>}
      {!rows && !error && <p role="status">Загрузка базовых планов…</p>}
      {rows?.length === 0 && <p className="ksg-empty">У графика пока нет базовых планов.</p>}
      {!!rows?.length && <div className="registry-table">
        <table>
          <thead><tr><th>Название</th><th>Источник</th><th>Работ</th><th>Слот</th><th>Действия</th></tr></thead>
          <tbody>{rows.map((row) => (
            <tr key={row.id}>
              <td><strong>{row.name}</strong></td><td>{row.source_name}</td><td>{row.work_count}</td>
              <td>{editable
                ? <select aria-label={`Слот ${row.name}`} disabled={busy} value={row.slot ?? ""}
                    onChange={(e) => void save(`/${row.id}/slot`, "PATCH", { version: row.version, slot: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">—</option>
                    {[1, 2, 3].map((slot) => <option key={slot} value={slot}>БП-{slot}</option>)}
                  </select>
                : row.slot ? `БП-${row.slot}` : "—"}</td>
              <td><div className="registry-actions">
                <button className="ksg-button compact" aria-pressed={selected === row.id} onClick={() => {
                  if (selected !== row.id) { setSelected(row.id); setComparison(null); }
                }}><GitCompare size={14} /> Сравнить</button>
                {editable && <>
                  <button className="ksg-button compact" disabled={busy} onClick={() => {
                    setDraft(null); setRemoval({ row, archive: false });
                  }}><Unlink size={14} /> Открепить</button>
                  <button className="ksg-button compact" disabled={busy} onClick={() => {
                    setDraft(null); setRemoval({ row, archive: true });
                  }}><Archive size={14} /> Архивировать</button>
                </>}
              </div></td>
            </tr>
          ))}</tbody>
        </table>
      </div>}
      {selected && <section className="baseline-comparison">
        <h3>Сравнение с «{rows?.find((row) => row.id === selected)?.name}»</h3>
        {!comparison && !error && <p role="status">Загрузка сравнения…</p>}
        {comparison?.length === 0 && <p className="ksg-empty">В сравниваемых графиках нет работ.</p>}
        {!!comparison?.length && <div className="registry-table">
          <table>
            <thead><tr><th>Работа</th><th>Базовые даты</th><th>Текущий прогноз</th><th>Фактические даты</th>
              <th>Сдвиг начала, дн.</th><th>Сдвиг окончания, дн.</th><th>Базовая стоимость</th><th>Текущая стоимость</th><th>Разница</th></tr></thead>
            <tbody>{comparison.map((item) => (
              <tr key={item.work_id ?? item.baseline_work_id}>
                <td>{item.code} · {item.title}
                  {item.status !== "matched" && <small>{item.status === "added" ? "Добавлена в текущий график" : "Отсутствует в текущем графике"}</small>}
                </td>
                <td>{range(item.baseline_start, item.baseline_finish)}</td>
                <td>{range(item.forecast_start, item.forecast_finish)}</td>
                <td>{range(item.actual_start, item.actual_finish)}</td>
                <td>{displayDelta(item.start_delta)}</td><td>{displayDelta(item.finish_delta)}</td>
                <td>{displayBudget(item.baseline_budget)}</td><td>{displayBudget(item.current_budget)}</td><td>{displayBudget(item.budget_delta)}</td>
              </tr>
            ))}</tbody>
          </table>
          <p>Положительный сдвиг означает более позднюю дату.</p>
        </div>}
      </section>}
    </section>
  );
}

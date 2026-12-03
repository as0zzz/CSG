import { FormEvent, useEffect, useState } from "react";
import { Archive, Pencil, Plus } from "lucide-react";
import { api, graphPath } from "./api";
import { ResourceAssignment, ResourceCatalog } from "./resourceTypes";
import { Task } from "./schedule";

type Props = {
  projectId: string; graphId: string | null; task: Task; editable: boolean;
  onChanged: (taskId: string, rows: ResourceAssignment[]) => void;
};
type Draft = { row: ResourceAssignment; intensity: string; planned: string; actual: string; remaining: string; rate: string; date: string };
const amount = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 4 });

export default function ResourceAssignments({ projectId, graphId, task, editable, onChanged }: Props) {
  const [catalog, setCatalog] = useState<ResourceCatalog>({ resources: [], roles: [] });
  const [choice, setChoice] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const assignments = task.resource_assignments ?? [];
  const path = `/projects/${projectId}/resources/works/${task.id}/assignments`;
  const planning = editable && (task.status ?? "planned") === "planned" && !task.actual_start && !draft?.row.has_usage;

  useEffect(() => {
    if (!editable) return;
    let active = true;
    api(`/projects/${projectId}/resources/catalog`)
      .then((result: ResourceCatalog) => { if (active) setCatalog(result); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [projectId, editable]);

  async function save(suffix: string, method: string, body: unknown) {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const result: ResourceAssignment[] = await api(graphPath(path + suffix, graphId), method, body);
      onChanged(task.id, result);
      setChoice(""); setDraft(null);
    } catch (reason) {
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }

  function edit(row: ResourceAssignment) {
    setDraft({ row, intensity: String(row.intensity), planned: String(row.planned_qty), actual: String(row.actual_qty),
      remaining: String(row.remaining_qty), rate: row.unit_rate === null ? "" : String(row.unit_rate), date: "" });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft || busy) return;
    const { row } = draft;
    const rate = draft.rate === "" ? null : Number(draft.rate);
    const actual = Number(draft.actual);
    const remaining = Number(draft.remaining);
    void save(`/${row.id}`, "PATCH", {
      version: row.version,
      ...(planning && Number(draft.intensity) !== row.intensity ? { intensity: Number(draft.intensity) } : {}),
      ...(planning && Number(draft.planned) !== row.planned_qty ? { planned_qty: Number(draft.planned) } : {}),
      ...(planning && rate !== row.unit_rate ? { unit_rate: rate } : {}),
      ...(actual !== row.actual_qty || (!row.has_usage && draft.date) ? { actual_qty: actual, used_on: draft.date || null } : {}),
      ...(remaining !== row.remaining_qty ? { remaining_qty: remaining } : {}),
    });
  }

  return (
    <details className="task-resources" open={assignments.length > 0}>
      <summary>Назначенные ресурсы ({assignments.length})</summary>
      {error && <p role="alert">{error}</p>}
      {editable && <form className="resource-add" onSubmit={(event) => {
        event.preventDefault();
        if (!choice) return;
        const [type, id] = choice.split(":");
        void save("", "POST", type === "item" ? { resource_id: id } : { role_id: id });
      }}>
        <label>Ресурс или роль
          <select required value={choice} onChange={(e) => setChoice(e.target.value)}>
            <option value="">Выбрать</option>
            <optgroup label="Ресурсы">
              {catalog.resources.filter((entry) => !assignments.some((row) => row.resource_id === entry.id))
                .map((entry) => <option key={entry.id} value={`item:${entry.id}`}>{entry.code} · {entry.name}</option>)}
            </optgroup>
            <optgroup label="Роли">
              {catalog.roles.filter((entry) => !assignments.some((row) => row.role_id === entry.id))
                .map((entry) => <option key={entry.id} value={`role:${entry.id}`}>{entry.code} · {entry.name}</option>)}
            </optgroup>
          </select>
        </label>
        <button type="submit" className="ksg-button" disabled={busy || !choice}><Plus size={14} /> Назначить</button>
      </form>}
      {assignments.map((row) => (
        <article className="resource-assignment" key={row.id}>
          <div className="resource-assignment-heading">
            <strong>{row.code} · {row.name}</strong>
            {editable && <button className="ksg-icon" disabled={busy} type="button" aria-label={`Редактировать ${row.name}`}
              onClick={() => edit(row)}><Pencil size={14} /></button>}
          </div>
          <dl>
            <div><dt>План</dt><dd>{amount.format(row.planned_qty)} {row.unit}</dd></div>
            <div><dt>Факт</dt><dd>{amount.format(row.actual_qty)} {row.unit}</dd></div>
            <div><dt>Остаток</dt><dd>{amount.format(row.remaining_qty)} {row.unit}</dd></div>
          </dl>
          <div className="resource-assignment-meta">
            {row.unit_rate !== null && <span>{amount.format(row.unit_rate)} ₽/ед.</span>}
            <span>К завершению {amount.format(row.forecast_qty)} {row.unit}</span>
          </div>
          {draft?.row.id === row.id && <form onSubmit={submit}>
            <div className="editor-grid">
              <label>Интенсивность, ед./ч <input type="number" min={0} step="0.0001" required disabled={!planning}
                value={draft.intensity} onChange={(e) => setDraft({ ...draft, intensity: e.target.value })} /></label>
              <label>План <input type="number" min={0} step="0.0001" required disabled={!planning}
                value={draft.planned} onChange={(e) => setDraft({ ...draft, planned: e.target.value })} /></label>
              <label>Факт <input type="number" min={0} step="0.0001" required
                value={draft.actual} onChange={(e) => setDraft({ ...draft, actual: e.target.value })} /></label>
              <label>Остаток <input type="number" min={0} step="0.0001" required
                value={draft.remaining} onChange={(e) => setDraft({ ...draft, remaining: e.target.value })} /></label>
              <label>Ставка, ₽/ед. <input type="number" min={0} step="0.0001" disabled={!planning}
                value={draft.rate} onChange={(e) => setDraft({ ...draft, rate: e.target.value })} /></label>
              {(!row.has_usage || Number(draft.actual) !== row.actual_qty) && <label>Дата факта
                <input type="date" value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} />
              </label>}
            </div>
            <div className="registry-actions">
              <button type="submit" className="ksg-primary" disabled={busy}>Сохранить назначение</button>
              <button type="button" className="ksg-button" disabled={busy} onClick={() => setDraft(null)}>Отмена</button>
              {!row.has_usage && row.actual_qty === 0 && <button className="ksg-button" type="button" disabled={busy}
                onClick={() => void save(`/${row.id}/archive`, "POST", { version: row.version })}>
                <Archive size={14} /> Снять
              </button>}
            </div>
          </form>}
        </article>
      ))}
    </details>
  );
}

import { FormEvent, useEffect, useState } from "react";
import { Archive, Pencil, Plus } from "lucide-react";
import { api } from "./api";
import { ProjectCalendar } from "./schedule";
import { ProjectResource, ResourceCatalog, ResourceKind, ResourceRole, RESOURCE_KINDS } from "./resourceTypes";

type Props = { projectId: string; calendars: ProjectCalendar[]; editable: boolean };
type Panel = "items" | "roles";
type RecordRow = ProjectResource | ResourceRole;
type Draft = Omit<ProjectResource, "id" | "version"> & { id?: string; version?: number };
const emptyCatalog: ResourceCatalog = { resources: [], roles: [] };

function isResource(row: RecordRow): row is ProjectResource {
  return "kind" in row;
}

function asDraft(row?: RecordRow): Draft {
  const resource = row && isResource(row) ? row : null;
  return {
    code: row?.code ?? "", name: row?.name ?? "", parent_id: row?.parent_id ?? null,
    calendar_id: row?.calendar_id ?? null, rate: row?.rate ?? null, intensity: row?.intensity ?? null,
    kind: resource?.kind ?? "labor", unit: resource?.unit ?? "ч", role_id: resource?.role_id ?? null,
    capacity: resource?.capacity ?? null, id: row?.id, version: row?.version,
  };
}

export default function ResourceDirectory({ projectId, calendars, editable }: Props) {
  const [panel, setPanel] = useState<Panel>("items");
  const [catalog, setCatalog] = useState<ResourceCatalog>(emptyCatalog);
  const [loaded, setLoaded] = useState(false);
  const [revision, setRevision] = useState(0);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [archive, setArchive] = useState<RecordRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/projects/${projectId}/resources`;
  const rows = panel === "items" ? catalog.resources : catalog.roles;

  useEffect(() => {
    let active = true;
    api(`${path}/catalog`).then((result: ResourceCatalog) => {
      if (active) { setCatalog(result); setLoaded(true); }
    }).catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [path, revision]);

  function choose(next: Panel) {
    setPanel(next); setDraft(null); setArchive(null); setError("");
  }

  async function save(change: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true); setError("");
    try {
      await change();
      setDraft(null); setArchive(null); setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    const { id, version, kind, unit, role_id, capacity, ...common } = draft;
    const values = { ...common, ...(panel === "items" ? { kind, unit, role_id, capacity } : {}) };
    void save(() => id ? api(`${path}/${panel}/${id}`, "PATCH", { ...values, version })
      : api(`${path}/${panel}`, "POST", values));
  }

  const numberOrNull = (value: string) => value === "" ? null : Number(value);
  const linkedOptions = new Map(rows.map((item) => [item.id, item]));
  const allowParent = (item: RecordRow) => {
    let current: RecordRow | undefined = item;
    while (current) {
      if (current.id === draft?.id) return false;
      current = current.parent_id ? linkedOptions.get(current.parent_id) : undefined;
    }
    return true;
  };

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Справочник ресурсов</h2>
        <button className="ksg-button" aria-pressed={panel === "items"} disabled={busy} onClick={() => choose("items")}>Ресурсы</button>
        <button className="ksg-button" aria-pressed={panel === "roles"} disabled={busy} onClick={() => choose("roles")}>Роли ресурсов</button>
        {editable && <button className="ksg-primary" disabled={busy} onClick={() => {
          setError(""); setArchive(null); setDraft(asDraft());
        }}><Plus size={16} /> {panel === "items" ? "Добавить ресурс" : "Добавить роль"}</button>}
      </div>
      {error && <p role="alert">{error}</p>}
      {!loaded && !error && <p role="status">Загрузка справочника…</p>}
      {draft && <form className="registry-form" onSubmit={submit}>
        <h3>{panel === "items" ? "Карточка ресурса" : "Карточка роли"}</h3>
        <label>Код <input required maxLength={40} value={draft.code} onChange={(e) => setDraft({ ...draft, code: e.target.value })} /></label>
        <label>Название <input required maxLength={200} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
        <label>Родитель
          <select value={draft.parent_id ?? ""} onChange={(e) => setDraft({ ...draft, parent_id: e.target.value || null })}>
            <option value="">Верхний уровень</option>
            {rows.filter(allowParent).map((item) => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
          </select>
        </label>
        {panel === "items" && <>
          <label>Тип
            <select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value as ResourceKind })}>
              {Object.entries(RESOURCE_KINDS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label>Единица <input maxLength={25} value={draft.unit} onChange={(e) => setDraft({ ...draft, unit: e.target.value })} /></label>
          <label>Роль
            <select value={draft.role_id ?? ""} onChange={(e) => setDraft({ ...draft, role_id: e.target.value || null })}>
              <option value="">Без роли</option>
              {catalog.roles.map((item) => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
            </select>
          </label>
          <label>Доступно, ед./ч <input type="number" min={0} step="0.0001" value={draft.capacity ?? ""}
            onChange={(e) => setDraft({ ...draft, capacity: numberOrNull(e.target.value) })} /></label>
        </>}
        <label>Календарь
          <select value={draft.calendar_id ?? ""} onChange={(e) => setDraft({ ...draft, calendar_id: e.target.value || null })}>
            <option value="">{panel === "items" && draft.role_id ? "По роли" : "Все дни рабочие"}</option>
            {calendars.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <label>Ставка, ₽/ед. <input type="number" min={0} step="0.0001" value={draft.rate ?? ""}
          onChange={(e) => setDraft({ ...draft, rate: numberOrNull(e.target.value) })} /></label>
        <label>Интенсивность, ед./ч <input type="number" min={0} step="0.0001" value={draft.intensity ?? ""}
          onChange={(e) => setDraft({ ...draft, intensity: numberOrNull(e.target.value) })} /></label>
        <div className="registry-actions">
          <button type="submit" className="ksg-primary" disabled={busy}>Сохранить</button>
          <button type="button" className="ksg-button" disabled={busy} onClick={() => setDraft(null)}>Отмена</button>
        </div>
      </form>}
      {archive && <div className="registry-form">
        <h3>Архивировать «{archive.name}»?</h3>
        <div className="registry-actions">
          <button className="ksg-primary" disabled={busy} onClick={() => void save(() => api(
            `${path}/${panel}/${archive.id}/archive`, "POST", { version: archive.version },
          ))}>В архив</button>
          <button className="ksg-button" disabled={busy} onClick={() => setArchive(null)}>Отмена</button>
        </div>
      </div>}
      {loaded && !rows.length && <p className="ksg-empty">{panel === "items" ? "В проекте ещё нет ресурсов." : "В проекте ещё нет ролей ресурсов."}</p>}
      {!!rows.length && <div className="registry-table">
        <table>
          <thead><tr><th>Код</th><th>Название</th><th>Родитель</th>{panel === "items" && <th>Тип и единица</th>}
            <th>Ставка, ₽/ед.</th><th>Интенсивность, ед./ч</th>{editable && <th>Действия</th>}</tr></thead>
          <tbody>{rows.map((item) => (
            <tr key={item.id}>
              <td>{item.code}</td><td><strong>{item.name}</strong></td>
              <td>{item.parent_id ? linkedOptions.get(item.parent_id)?.name ?? "—" : "—"}</td>
              {isResource(item) && <td>{RESOURCE_KINDS[item.kind]}{item.unit && ` · ${item.unit}`}</td>}
              <td>{item.rate ?? "—"}</td><td>{item.intensity ?? "—"}</td>
              {editable && <td><div className="registry-actions">
                <button className="ksg-button compact" disabled={busy} onClick={() => {
                  setError(""); setArchive(null); setDraft(asDraft(item));
                }}><Pencil size={14} /> Карточка</button>
                <button className="ksg-button compact" disabled={busy} onClick={() => {
                  setError(""); setDraft(null); setArchive(item);
                }}><Archive size={14} /> В архив</button>
              </div></td>}
            </tr>
          ))}</tbody>
        </table>
      </div>}
    </section>
  );
}

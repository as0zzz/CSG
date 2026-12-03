import { FormEvent, useEffect, useState } from "react";
import { Archive, Copy, FolderOpen, Pencil, Plus, RotateCcw } from "lucide-react";
import { api } from "./api";
import { dateLabel } from "./schedule";

type Attributes = { name: string; folder: string; description: string; start_date: string };
export type RegistryEntry = Attributes & {
  id: string | null;
  code: string;
  version?: number;
  primary: boolean;
  archived_at: string | null;
  forecast_start: string | null;
  forecast_end: string | null;
  work_count: number;
};
type Draft = Attributes & { mode: "create" | "copy" | "edit"; source?: RegistryEntry; include_fact: boolean };
type Props = {
  projectId: string;
  projectStart: string;
  canEdit: boolean;
  onOpen: (id: string | null) => void;
  onUpdate: (entry: RegistryEntry) => void;
};

function draftFrom(mode: Draft["mode"], source: RegistryEntry): Draft {
  return {
    mode, source, include_fact: false,
    name: mode === "copy" ? `${source.name.slice(0, 192)} — копия` : source.name,
    start_date: source.start_date, folder: source.folder, description: source.description,
  };
}

export default function ScheduleRegistry({ projectId, projectStart, canEdit, onOpen, onUpdate }: Props) {
  const [entries, setEntries] = useState<RegistryEntry[] | null>(null);
  const [query, setQuery] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const path = `/projects/${projectId}/schedule-registry`;

  useEffect(() => {
    let active = true;
    api(path)
      .then((items: RegistryEntry[]) => { if (active) setEntries(items); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [path, revision]);

  async function save(change: () => Promise<RegistryEntry>) {
    setBusy(true);
    setError("");
    try {
      const saved = await change();
      onUpdate(saved);
      if (draft && draft.mode !== "edit") setShowArchived(false);
      setDraft(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft || busy) return;
    const { mode, source, include_fact, ...attributes } = draft;
    if (mode === "copy" && source) {
      void save(() => api(`${path}/${source.id ?? "primary"}/copy`, "POST", { ...attributes, include_fact }));
    } else if (mode === "edit" && source?.id) {
      void save(() => api(`${path}/${source.id}`, "PATCH", { ...attributes, version: source.version }));
    } else {
      void save(() => api(path, "POST", attributes));
    }
  }

  const activeCount = entries?.filter((item) => !item.archived_at).length ?? 0;
  const archivedCount = entries?.filter((item) => Boolean(item.archived_at)).length ?? 0;
  const term = query.trim().toLocaleLowerCase();
  const visible = entries?.filter((item) => Boolean(item.archived_at) === showArchived &&
    [item.code, item.name, item.folder].some((value) => value.toLocaleLowerCase().includes(term)));

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Реестр КСГ</h2>
        <button type="button" className="ksg-button" aria-pressed={!showArchived} onClick={() => { setShowArchived(false); setDraft(null); }}>
          Активные{entries ? ` (${activeCount})` : ""}
        </button>
        <button type="button" className="ksg-button" aria-pressed={showArchived} onClick={() => { setShowArchived(true); setDraft(null); }}>
          Архив{entries ? ` (${archivedCount})` : ""}
        </button>
        <input aria-label="Поиск графиков" placeholder="Код, название или папка" value={query} onChange={(e) => setQuery(e.target.value)} />
        {canEdit && !showArchived && (
          <button className="ksg-primary" disabled={busy} onClick={() => setDraft({
            mode: "create", name: "", folder: "", description: "", start_date: projectStart, include_fact: false,
          })}>
            <Plus size={16} /> Создать график
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {draft && (
        <form className="registry-form" onSubmit={submit}>
          <h3>{draft.mode === "copy" ? "Копирование графика" : draft.mode === "edit" ? "Карточка графика" : "Новый график проекта"}</h3>
          <label>Название
            <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} maxLength={200} required />
          </label>
          <label>Папка
            <input value={draft.folder} onChange={(e) => setDraft({ ...draft, folder: e.target.value })} maxLength={150} />
          </label>
          <label>Плановое начало
            <input type="date" min="2000-01-01" max="2100-01-01" value={draft.start_date} onChange={(e) => setDraft({ ...draft, start_date: e.target.value })} required />
          </label>
          <label>Описание
            <textarea value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} maxLength={1000} />
          </label>
          {draft.mode === "copy" && (
            <label className="registry-checkbox">
              <input type="checkbox" checked={draft.include_fact} onChange={(e) => setDraft({ ...draft, include_fact: e.target.checked })} />
              Скопировать фактические показатели
            </label>
          )}
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>Сохранить</button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setDraft(null)}>Отмена</button>
          </div>
        </form>
      )}
      {!entries && !error && <p role="status">Загрузка реестра…</p>}
      {visible?.length === 0 && <p className="ksg-empty">{showArchived ? "В архиве нет подходящих графиков." : "Графики не найдены."}</p>}
      {!!visible?.length && (
        <div className="registry-table">
          <table>
            <thead>
              <tr><th>Код</th><th>Название</th><th>Папка</th><th>Прогноз</th><th>Работ</th><th>Действия</th></tr>
            </thead>
            <tbody>
              {visible.map((item) => (
                <tr key={item.id ?? "primary"}>
                  <td>{item.code}</td>
                  <td>
                    <strong>{item.name}</strong>
                    {item.primary && <small>Основной график</small>}
                    {item.archived_at && <small>В архиве с {dateLabel(item.archived_at.slice(0, 10))}</small>}
                  </td>
                  <td>{item.folder || "—"}</td>
                  <td>{item.forecast_start && item.forecast_end
                    ? `${dateLabel(item.forecast_start)} – ${dateLabel(item.forecast_end)}`
                    : "—"}</td>
                  <td>{item.work_count}</td>
                  <td>
                    <div className="registry-actions">
                      <button className="ksg-button compact" onClick={() => onOpen(item.id)} disabled={busy}><FolderOpen size={14} /> Открыть</button>
                      {canEdit && (
                        <button className="ksg-button compact" onClick={() => setDraft(draftFrom("copy", item))} disabled={busy}><Copy size={14} /> Копировать</button>
                      )}
                      {canEdit && item.id && !item.archived_at && (
                        <button className="ksg-button compact" onClick={() => setDraft(draftFrom("edit", item))} disabled={busy}><Pencil size={14} /> Карточка</button>
                      )}
                      {canEdit && item.id && (
                        <button className="ksg-button compact" disabled={busy} onClick={() => void save(() => api(
                          `${path}/${item.id}/archive`, "PATCH", { version: item.version, archived: !item.archived_at },
                        ))}>
                          {item.archived_at ? <><RotateCcw size={14} /> Восстановить</> : <><Archive size={14} /> В архив</>}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

import { FormEvent, useState } from "react";
import { Archive, Pencil, Plus, X } from "lucide-react";
import { api } from "./api";
import { ProjectCalendar } from "./schedule";

type Props = {
  projectId: string;
  calendars: ProjectCalendar[];
  editable: boolean;
  onChanged: () => Promise<void>;
};
type Draft = Omit<ProjectCalendar, "id" | "version"> & { id?: string; version?: number };
const days = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];

export default function ProjectCalendars({ projectId, calendars, editable, onChanged }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [archive, setArchive] = useState<ProjectCalendar | null>(null);
  const [replacement, setReplacement] = useState("");
  const [reassign, setReassign] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/projects/${projectId}/calendars`;

  async function persist(save: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await save();
      setDraft(null);
      setArchive(null);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft || busy) return;
    const { id, version, ...data } = draft;
    void persist(() => id ? api(`${path}/${id}`, "PATCH", { ...data, version }) : api(path, "POST", data));
  }

  function changeDay(index: number, hours: string) {
    setDraft((current) => current && {
      ...current,
      week_minutes: current.week_minutes.map((value, i) => index === i ? Math.round(Number(hours) * 60) : value),
    });
  }

  function changeException(index: number, delta: Partial<ProjectCalendar["exceptions"][number]>) {
    setDraft((current) => current && {
      ...current,
      exceptions: current.exceptions.map((item, i) => i === index ? { ...item, ...delta } : item),
    });
  }

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Рабочие календари</h2>
        {editable && <button className="ksg-primary" disabled={busy} onClick={() => {
          setError(""); setArchive(null);
          setDraft({ name: "", is_default: false, week_minutes: [480, 480, 480, 480, 480, 0, 0], exceptions: [] });
        }}><Plus size={16} /> Новый календарь</button>}
      </div>
      {error && <p role="alert">{error}</p>}
      {draft && (
        <form className="registry-form calendar-form" onSubmit={submit}>
          <h3>{draft.id ? "Редактирование календаря" : "Новый календарь"}</h3>
          <label>Название <input maxLength={150} value={draft.name} required
            onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
          <label className="registry-checkbox">
            <input type="checkbox" checked={draft.is_default} onChange={(e) => setDraft({ ...draft, is_default: e.target.checked })} />
            По умолчанию для новых работ
          </label>
          <fieldset>
            <legend>Рабочие часы недели</legend>
            <div className="calendar-week">
              {days.map((name, index) => (
                <label key={name}>{name}
                  <input type="number" min={0} max={24} step="any" required
                    value={Math.round(draft.week_minutes[index] / 60 * 100) / 100}
                    onChange={(e) => changeDay(index, e.target.value)} />
                </label>
              ))}
            </div>
            <small>День с нулём рабочих часов считается выходным.</small>
          </fieldset>
          <fieldset>
            <legend>Исключения</legend>
            {draft.exceptions.map((item, index) => (
              <div key={index} className="calendar-exception">
                <label>Дата <input type="date" required value={item.date} onChange={(e) => changeException(index, { date: e.target.value })} /></label>
                <label>Рабочие часы <input type="number" min={0} max={24} step="any" required
                  value={Math.round(item.minutes / 60 * 100) / 100}
                  onChange={(e) => changeException(index, { minutes: Math.round(Number(e.target.value) * 60) })} /></label>
                <button className="ksg-icon" type="button" aria-label="Убрать исключение"
                  onClick={() => setDraft({ ...draft, exceptions: draft.exceptions.filter((_, i) => i !== index) })}><X size={15} /></button>
              </div>
            ))}
            <button type="button" className="ksg-button" onClick={() => setDraft({ ...draft, exceptions: [...draft.exceptions, { date: "", minutes: 0 }] })}>
              <Plus size={14} /> Исключение
            </button>
          </fieldset>
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>Сохранить</button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setDraft(null)}>Отмена</button>
          </div>
        </form>
      )}
      {archive && (
        <form className="registry-form" onSubmit={(event) => {
          event.preventDefault();
          if (!busy) void persist(() => api(`${path}/${archive.id}/archive`, "POST", {
            version: archive.version, reassign, replacement_id: replacement || null,
          }));
        }}>
          <h3>Архивировать «{archive.name}»</h3>
          <label className="registry-checkbox">
            <input type="checkbox" checked={reassign} onChange={(e) => setReassign(e.target.checked)} />
            Переназначить календарь связанных работ
          </label>
          {reassign && <label>Календарь взамен
            <select value={replacement} onChange={(e) => setReplacement(e.target.value)}>
              <option value="">Все дни рабочие</option>
              {calendars.filter((item) => item.id !== archive.id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>}
          <div className="registry-actions">
            <button className="ksg-primary" disabled={busy}>В архив</button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setArchive(null)}>Отмена</button>
          </div>
        </form>
      )}
      <div className="registry-table">
        <table>
          <thead><tr><th>Календарь</th><th>Рабочие дни</th><th>Исключения</th>{editable && <th>Действия</th>}</tr></thead>
          <tbody>
            <tr><td>Все дни рабочие</td><td>Пн–Вс</td><td>—</td>{editable && <td />}</tr>
            {calendars.map((item) => (
              <tr key={item.id}>
                <td><strong>{item.name}</strong>{item.is_default && <small>По умолчанию</small>}</td>
                <td>{days.filter((_, index) => item.week_minutes[index] > 0).map((name) => name.slice(0, 2)).join(", ")}</td>
                <td>{item.exceptions.length}</td>
                {editable && <td><div className="registry-actions">
                  <button className="ksg-button compact" disabled={busy} onClick={() => {
                    setError(""); setArchive(null); setDraft(item);
                  }}><Pencil size={14} /> Карточка</button>
                  <button className="ksg-button compact" disabled={busy} onClick={() => {
                    setError(""); setDraft(null); setArchive(item); setReassign(false); setReplacement("");
                  }}><Archive size={14} /> В архив</button>
                </div></td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

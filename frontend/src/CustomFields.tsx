import { FormEvent, useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "./api";

export type CustomFieldGroupItem = {
  id: string;
  name: string;
  position: number;
};

export type CustomFieldItem = {
  id: string;
  group_id: string | null;
  code: string;
  name: string;
  field_type: "text" | "number" | "date" | "boolean" | "select";
  options: string[];
  required: boolean;
  position: number;
};

type Props = {
  projectId: string;
  editable: boolean;
  onChanged: () => Promise<void>;
};

const TYPE_LABELS: Record<CustomFieldItem["field_type"], string> = {
  text: "Текст",
  number: "Число",
  date: "Дата",
  boolean: "Да / Нет",
  select: "Список",
};

export default function CustomFields({ projectId, editable, onChanged }: Props) {
  const [groups, setGroups] = useState<CustomFieldGroupItem[]>([]);
  const [fields, setFields] = useState<CustomFieldItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [groupDraft, setGroupDraft] = useState<{ id?: string; name: string; position: string } | null>(null);
  const [fieldDraft, setFieldDraft] = useState<{
    id?: string;
    code: string;
    name: string;
    field_type: CustomFieldItem["field_type"];
    group_id: string;
    optionsText: string;
    required: boolean;
    position: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const basePath = `/projects/${projectId}/custom-fields`;

  useEffect(() => {
    let active = true;
    api(basePath)
      .then((res: { groups: CustomFieldGroupItem[]; fields: CustomFieldItem[] }) => {
        if (!active) return;
        setGroups(res.groups);
        setFields(res.fields);
        setLoaded(true);
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [basePath, revision]);

  async function submitGroup(e: FormEvent) {
    e.preventDefault();
    if (busy || !groupDraft) return;
    setBusy(true);
    setError("");
    try {
      const payload = { name: groupDraft.name.trim(), position: Number(groupDraft.position) || 0 };
      if (groupDraft.id) {
        await api(`${basePath}/groups/${groupDraft.id}`, "PATCH", payload);
      } else {
        await api(`${basePath}/groups`, "POST", payload);
      }
      setGroupDraft(null);
      setRevision((v) => v + 1);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function removeGroup(id: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`${basePath}/groups/${id}`, "DELETE");
      setRevision((v) => v + 1);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitField(e: FormEvent) {
    e.preventDefault();
    if (busy || !fieldDraft) return;
    setBusy(true);
    setError("");
    try {
      const payload = {
        code: fieldDraft.code.trim(),
        name: fieldDraft.name.trim(),
        field_type: fieldDraft.field_type,
        group_id: fieldDraft.group_id || null,
        options:
          fieldDraft.field_type === "select"
            ? fieldDraft.optionsText
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean)
            : [],
        required: fieldDraft.required,
        position: Number(fieldDraft.position) || 0,
      };
      if (fieldDraft.id) {
        await api(`${basePath}/fields/${fieldDraft.id}`, "PATCH", payload);
      } else {
        await api(`${basePath}/fields`, "POST", payload);
      }
      setFieldDraft(null);
      setRevision((v) => v + 1);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function removeField(id: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`${basePath}/fields/${id}`, "DELETE");
      setRevision((v) => v + 1);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const groupName = (gid: string | null) => groups.find((g) => g.id === gid)?.name ?? "Без группы";

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Пользовательские поля и группы</h2>
        {editable && (
          <div className="registry-actions">
            <button
              className="ksg-button"
              disabled={busy}
              onClick={() => {
                setError("");
                setFieldDraft(null);
                setGroupDraft({ name: "", position: String(groups.length * 10) });
              }}
            >
              <Plus size={16} /> Новая группа
            </button>
            <button
              className="ksg-primary"
              disabled={busy}
              onClick={() => {
                setError("");
                setGroupDraft(null);
                setFieldDraft({
                  code: "",
                  name: "",
                  field_type: "text",
                  group_id: "",
                  optionsText: "",
                  required: false,
                  position: String(fields.length * 10),
                });
              }}
            >
              <Plus size={16} /> Новое поле
            </button>
          </div>
        )}
      </div>

      {error && <p role="alert">{error}</p>}

      {groupDraft && (
        <form className="registry-form" onSubmit={submitGroup}>
          <h3>{groupDraft.id ? "Редактировать группу" : "Новая группа полей"}</h3>
          <label>
            Название группы
            <input
              required
              maxLength={120}
              value={groupDraft.name}
              onChange={(e) => setGroupDraft({ ...groupDraft, name: e.target.value })}
            />
          </label>
          <label>
            Порядок
            <input
              type="number"
              min={0}
              max={10000}
              value={groupDraft.position}
              onChange={(e) => setGroupDraft({ ...groupDraft, position: e.target.value })}
            />
          </label>
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>
              Сохранить
            </button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setGroupDraft(null)}>
              Отмена
            </button>
          </div>
        </form>
      )}

      {fieldDraft && (
        <form className="registry-form" onSubmit={submitField}>
          <h3>{fieldDraft.id ? "Редактировать поле" : "Новое пользовательское поле"}</h3>
          <label>
            Код (латиница, цифры, _ . -)
            <input
              required
              maxLength={64}
              pattern="^[A-Za-z0-9_.-]+$"
              value={fieldDraft.code}
              onChange={(e) => setFieldDraft({ ...fieldDraft, code: e.target.value })}
            />
          </label>
          <label>
            Название
            <input
              required
              maxLength={120}
              value={fieldDraft.name}
              onChange={(e) => setFieldDraft({ ...fieldDraft, name: e.target.value })}
            />
          </label>
          <label>
            Тип данных
            <select
              value={fieldDraft.field_type}
              onChange={(e) =>
                setFieldDraft({ ...fieldDraft, field_type: e.target.value as CustomFieldItem["field_type"] })
              }
            >
              {Object.entries(TYPE_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {fieldDraft.field_type === "select" && (
            <label>
              Варианты (через запятую)
              <input
                required
                value={fieldDraft.optionsText}
                placeholder="Вариант 1, Вариант 2"
                onChange={(e) => setFieldDraft({ ...fieldDraft, optionsText: e.target.value })}
              />
            </label>
          )}
          <label>
            Группа
            <select
              value={fieldDraft.group_id}
              onChange={(e) => setFieldDraft({ ...fieldDraft, group_id: e.target.value })}
            >
              <option value="">Без группы</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <label className="registry-checkbox">
            <input
              type="checkbox"
              checked={fieldDraft.required}
              onChange={(e) => setFieldDraft({ ...fieldDraft, required: e.target.checked })}
            />
            Обязательное поле
          </label>
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>
              Сохранить
            </button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setFieldDraft(null)}>
              Отмена
            </button>
          </div>
        </form>
      )}

      {!loaded && !error && <p role="status">Загрузка полей…</p>}

      {loaded && groups.length > 0 && (
        <div className="registry-table">
          <h3>Группы</h3>
          <table>
            <thead>
              <tr>
                <th>Название</th>
                <th>Порядок</th>
                {editable && <th>Действия</th>}
              </tr>
            </thead>
            <tbody>
              {groups.map((g) => (
                <tr key={g.id}>
                  <td><strong>{g.name}</strong></td>
                  <td>{g.position}</td>
                  {editable && (
                    <td>
                      <div className="registry-actions">
                        <button
                          className="ksg-button compact"
                          onClick={() => setGroupDraft({ id: g.id, name: g.name, position: String(g.position) })}
                        >
                          <Pencil size={14} /> Изменить
                        </button>
                        <button className="ksg-button compact" onClick={() => void removeGroup(g.id)}>
                          <Trash2 size={14} /> Удалить
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {loaded && fields.length === 0 && (
        <p className="ksg-empty">Пользовательские поля в проекте пока не настроены.</p>
      )}

      {loaded && fields.length > 0 && (
        <div className="registry-table">
          <h3>Поля работ</h3>
          <table>
            <thead>
              <tr>
                <th>Код</th>
                <th>Название</th>
                <th>Тип</th>
                <th>Группа</th>
                <th>Обязательность</th>
                {editable && <th>Действия</th>}
              </tr>
            </thead>
            <tbody>
              {fields.map((f) => (
                <tr key={f.id}>
                  <td><code>{f.code}</code></td>
                  <td><strong>{f.name}</strong></td>
                  <td>
                    {TYPE_LABELS[f.field_type]}
                    {f.field_type === "select" && f.options.length > 0 && (
                      <small> ({f.options.join(", ")})</small>
                    )}
                  </td>
                  <td>{groupName(f.group_id)}</td>
                  <td>{f.required ? "Да" : "Нет"}</td>
                  {editable && (
                    <td>
                      <div className="registry-actions">
                        <button
                          className="ksg-button compact"
                          onClick={() =>
                            setFieldDraft({
                              id: f.id,
                              code: f.code,
                              name: f.name,
                              field_type: f.field_type,
                              group_id: f.group_id ?? "",
                              optionsText: f.options.join(", "),
                              required: f.required,
                              position: String(f.position),
                            })
                          }
                        >
                          <Pencil size={14} /> Изменить
                        </button>
                        <button className="ksg-button compact" onClick={() => void removeField(f.id)}>
                          <Trash2 size={14} /> Удалить
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

import { FormEvent, useEffect, useState } from "react";
import { GitCompare, Plus, RotateCcw } from "lucide-react";
import { api, graphPath } from "./api";

type Props = {
  projectId: string;
  graphId: string | null;
  editable: boolean;
  onOpenGraph: (id: string) => void;
};

type RevisionItem = {
  id: string;
  ordinal: number;
  label: string;
  action: string;
  created_at: string;
  work_count: number;
};

type RevisionDiffWork = {
  id: string;
  code: string;
  title: string;
  saved_start: string | null;
  saved_finish: string | null;
  current_start: string | null;
  current_finish: string | null;
  status: "added" | "removed" | "changed" | "same";
};

type RevisionDetail = RevisionItem & { works: RevisionDiffWork[] };

const ACTION_LABELS: Record<string, string> = {
  checkpoint: "Контрольная точка",
  restore: "Восстановление",
  seed: "Начальное состояние",
  task_create: "Создание работы",
  task_update: "Изменение работы",
  task_archive: "Удаление работы",
  wbs_update: "Изменение ИСР",
  resource_update: "Изменение ресурсов",
  registry_update: "Изменение графика",
};

const STATUS_LABELS: Record<RevisionDiffWork["status"], string> = {
  same: "Без изменений",
  changed: "Изменена",
  added: "Добавлена позже",
  removed: "Удалена в текущем",
};

const displayDate = (value: string) =>
  new Date(`${value}T00:00:00Z`).toLocaleDateString("ru-RU", { timeZone: "UTC" });

const displayTimestamp = (value: string) =>
  new Date(value).toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

function range(first: string | null, last: string | null) {
  if (!first && !last) return "—";
  if (!first || !last || first === last) return displayDate((first ?? last)!);
  return `${displayDate(first)} – ${displayDate(last)}`;
}

export default function ScheduleHistory({ projectId, graphId, editable, onOpenGraph }: Props) {
  const [rows, setRows] = useState<RevisionItem[] | null>(null);
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RevisionDetail | null>(null);
  const [checkpointName, setCheckpointName] = useState<string | null>(null);
  const [restoreTarget, setRestoreTarget] = useState<{ row: RevisionItem; name: string } | null>(null);
  const [restoredGraph, setRestoredGraph] = useState<{ id: string; code: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const basePath = `/projects/${projectId}/schedule-history`;

  useEffect(() => {
    let active = true;
    api(graphPath(basePath, graphId))
      .then((res: { items: RevisionItem[]; next_before: number | null }) => {
        if (!active) return;
        setRows(res.items);
        setNextBefore(res.next_before);
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [basePath, graphId, revision]);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    api(graphPath(`${basePath}/${selected}`, graphId))
      .then((res: RevisionDetail) => {
        if (active) setDetail(res);
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [selected, basePath, graphId, revision]);

  async function loadMore() {
    if (busy || nextBefore === null) return;
    setBusy(true);
    setError("");
    try {
      const separator = basePath.includes("?") ? "&" : "?";
      const pathWithGraph = graphPath(basePath, graphId);
      const url = `${pathWithGraph}${pathWithGraph.includes("?") ? "&" : separator}before=${nextBefore}`;
      const res: { items: RevisionItem[]; next_before: number | null } = await api(url);
      setRows((prev) => [...(prev ?? []), ...res.items]);
      setNextBefore(res.next_before);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function createCheckpoint(event: FormEvent) {
    event.preventDefault();
    if (busy || checkpointName === null || !checkpointName.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api(graphPath(basePath, graphId), "POST", { name: checkpointName.trim() });
      setCheckpointName(null);
      setRevision((v) => v + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitRestore(event: FormEvent) {
    event.preventDefault();
    if (busy || !restoreTarget || !restoreTarget.name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const result: { id: string; code: string; name: string } = await api(
        graphPath(`${basePath}/${restoreTarget.row.id}/restore`, graphId),
        "POST",
        { name: restoreTarget.name.trim() },
      );
      setRestoreTarget(null);
      setRestoredGraph(result);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>История версий графика</h2>
        {editable && (
          <button
            className="ksg-primary"
            disabled={busy}
            onClick={() => {
              setError("");
              setRestoreTarget(null);
              setCheckpointName("");
            }}
          >
            <Plus size={16} /> Сохранить версию
          </button>
        )}
      </div>

      {error && <p role="alert">{error}</p>}

      {restoredGraph && (
        <div className="registry-form" role="status">
          <p>
            Восстановлен новый график <strong>{restoredGraph.code} · {restoredGraph.name}</strong>.
          </p>
          <div className="registry-actions">
            <button className="ksg-primary" onClick={() => onOpenGraph(restoredGraph.id)}>
              Открыть график
            </button>
            <button className="ksg-button" onClick={() => setRestoredGraph(null)}>
              Скрыть
            </button>
          </div>
        </div>
      )}

      {checkpointName !== null && (
        <form className="registry-form" onSubmit={createCheckpoint}>
          <h3>Новая контрольная версия</h3>
          <label style={{ gridColumn: "1 / -1", maxWidth: "480px" }}>
            Название версии
            <input
              required
              maxLength={200}
              value={checkpointName}
              placeholder="Например: Перед корректировкой сроков"
              onChange={(e) => setCheckpointName(e.target.value)}
            />
          </label>
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>
              Сохранить
            </button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setCheckpointName(null)}>
              Отмена
            </button>
          </div>
        </form>
      )}

      {restoreTarget && (
        <form className="registry-form" onSubmit={submitRestore}>
          <h3>Восстановить версию №{restoreTarget.row.ordinal} в новый график</h3>
          <label style={{ gridColumn: "1 / -1", maxWidth: "480px" }}>
            Название нового графика
            <input
              required
              maxLength={200}
              value={restoreTarget.name}
              onChange={(e) => setRestoreTarget({ ...restoreTarget, name: e.target.value })}
            />
          </label>
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>
              Восстановить
            </button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setRestoreTarget(null)}>
              Отмена
            </button>
          </div>
        </form>
      )}

      {!rows && !error && <p role="status">Загрузка истории версий…</p>}
      {rows?.length === 0 && <p className="ksg-empty">История версий для этого графика пока пуста.</p>}

      {!!rows?.length && (
        <div className="registry-table">
          <table>
            <thead>
              <tr>
                <th>№</th>
                <th>Версия</th>
                <th>Событие</th>
                <th>Дата и время</th>
                <th>Работ</th>
                <th>Действия</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.ordinal}</td>
                  <td><strong>{row.label || "—"}</strong></td>
                  <td>{ACTION_LABELS[row.action] ?? row.action}</td>
                  <td>{displayTimestamp(row.created_at)}</td>
                  <td>{row.work_count}</td>
                  <td>
                    <div className="registry-actions">
                      <button
                        className="ksg-button compact"
                        aria-pressed={selected === row.id}
                        onClick={() => {
                          if (selected !== row.id) {
                            setSelected(row.id);
                            setDetail(null);
                          }
                        }}
                      >
                        <GitCompare size={14} /> Сравнить
                      </button>
                      {editable && (
                        <button
                          className="ksg-button compact"
                          disabled={busy}
                          onClick={() => {
                            setCheckpointName(null);
                            setError("");
                            setRestoreTarget({
                              row,
                              name: `Восстановление №${row.ordinal}${row.label ? ` (${row.label})` : ""}`.slice(0, 200),
                            });
                          }}
                        >
                          <RotateCcw size={14} /> Восстановить
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {nextBefore !== null && (
            <div className="registry-actions">
              <button className="ksg-button" disabled={busy} onClick={() => void loadMore()}>
                Загрузить ещё
              </button>
            </div>
          )}
        </div>
      )}

      {selected && (
        <section className="baseline-comparison">
          <h3>Сравнение версии №{rows?.find((row) => row.id === selected)?.ordinal} с текущим графиком</h3>
          {!detail && !error && <p role="status">Загрузка сравнения…</p>}
          {detail?.works.length === 0 && <p className="ksg-empty">В сравниваемых версиях нет работ.</p>}
          {!!detail?.works.length && (
            <div className="registry-table">
              <table>
                <thead>
                  <tr>
                    <th>Работа</th>
                    <th>Статус</th>
                    <th>Даты в версии</th>
                    <th>Текущие даты</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.works.map((item) => (
                    <tr key={`${item.id}-${item.status}`}>
                      <td>{item.code} · {item.title}</td>
                      <td>{STATUS_LABELS[item.status]}</td>
                      <td>{range(item.saved_start, item.saved_finish)}</td>
                      <td>{range(item.current_start, item.current_finish)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </section>
  );
}

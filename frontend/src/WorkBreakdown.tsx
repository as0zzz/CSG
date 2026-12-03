import { FormEvent, useEffect, useState } from "react";
import { Archive, ArrowDown, ArrowUp, ChevronDown, ChevronRight, Copy, Pencil, Plus, RotateCcw } from "lucide-react";
import { api, graphPath } from "./api";
import { dateLabel, Task, WbsNode } from "./schedule";
import { activeWbsRows, wbsForecast } from "./wbs";

type Props = {
  projectId: string;
  graphId: string | null;
  nodes: WbsNode[];
  tasks: Task[];
  editable: boolean;
  taskEditable: boolean;
  onChanged: () => Promise<void>;
  onOpenTask: (task: Task) => void;
  onNewTask: (nodeId: string | null) => void;
};
type Edit = {
  kind: "new" | "rename" | "move" | "copy";
  name: string;
  code: string;
  count: number;
  parent: string | null;
  target: string | null;
};
type GraphOption = { id: string | null; code: string; name: string; archived_at: string | null };

export default function WorkBreakdown({
  projectId, graphId, nodes, tasks, editable, taskEditable, onChanged, onOpenTask, onNewTask,
}: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [edit, setEdit] = useState<Edit | null>(null);
  const [showArchive, setShowArchive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [graphs, setGraphs] = useState<GraphOption[]>([]);
  const [targets, setTargets] = useState<WbsNode[] | null>(null);
  const structure = activeWbsRows(nodes);
  const activeParents = new Set(structure.map(({ node }) => node.parent_id));
  const archivedNodes = nodes.filter((node) => node.archived_at);
  const archivedIds = new Set(archivedNodes.map((node) => node.id));
  const { groups, forecast } = wbsForecast(structure, tasks);
  const selected = structure.find(({ node }) => node.id === selectedId)?.node;
  const targetGraph = edit?.kind === "copy" ? edit.target : graphId;
  const path = `/projects/${projectId}/wbs`;

  useEffect(() => {
    if (edit?.kind !== "copy") return;
    let active = true;
    api(`/projects/${projectId}/schedule-registry`)
      .then((items: GraphOption[]) => { if (active) setGraphs(items.filter((item) => !item.archived_at)); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [edit?.kind, projectId]);

  useEffect(() => {
    if (targetGraph === graphId) return;
    let active = true;
    api(graphPath(path, targetGraph))
      .then((items: WbsNode[]) => { if (active) setTargets(items); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [path, targetGraph, graphId]);

  const possibleParents = (targetGraph === graphId ? structure : activeWbsRows(targets ?? []))
    .filter((row) => edit?.kind !== "move" || (row.node.id !== selectedId && !row.parents.includes(selectedId ?? "")));
  const siblings = selected ? structure.filter(({ node }) => node.parent_id === selected.parent_id) : [];
  const selectedPosition = siblings.findIndex(({ node }) => node.id === selectedId);

  async function save(suffix: string, method: string, data: unknown) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api(graphPath(path + suffix, graphId), method, data);
      setEdit(null);
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!edit) return;
    if (edit.kind === "new") {
      void save("", "POST", { name: edit.name, parent_id: edit.parent, count: edit.count });
    } else if (selected) {
      if (edit.kind === "rename") {
        void save(`/${selected.id}`, "PATCH", { name: edit.name, code: edit.code, version: selected.version });
      } else if (edit.kind === "move") {
        void save(`/${selected.id}/move`, "PATCH", { parent_id: edit.parent, version: selected.version });
      } else {
        void save(`/${selected.id}/copy`, "POST", { parent_id: edit.parent, target_graph: edit.target });
      }
    }
  }

  function draft(kind: Edit["kind"], parent: string | null) {
    setError("");
    setEdit({ kind, parent, target: graphId, name: kind === "rename" ? selected?.name ?? "" : "", code: selected?.code ?? "", count: 1 });
  }

  function step(direction: -1 | 1) {
    if (!selected) return;
    const before = siblings[selectedPosition + (direction === -1 ? -1 : 2)]?.node.id ?? null;
    void save(`/${selected.id}/move`, "PATCH", { parent_id: selected.parent_id, before_id: before, version: selected.version });
  }

  function flip(nodeId: string) {
    setCollapsed((previous) => {
      const next = new Set(previous);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  }

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Иерархическая структура работ</h2>
        <button type="button" className="ksg-button" aria-pressed={!showArchive} onClick={() => setShowArchive(false)}>
          Структура ({nodes.length - archivedNodes.length})
        </button>
        <button type="button" className="ksg-button" aria-pressed={showArchive} onClick={() => setShowArchive(true)}>
          Архив ({archivedNodes.length})
        </button>
        {editable && !showArchive && (
          <button className="ksg-primary" disabled={busy} onClick={() => draft("new", null)}><Plus size={16} /> Элемент верхнего уровня</button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {!showArchive && selected && !edit && (
        <div className="registry-actions wbs-toolbar">
          <strong>{selected.name}</strong>
          {editable && <>
            <button className="ksg-button" disabled={busy} onClick={() => draft("new", selected.id)}><Plus size={14} /> Дочерний элемент</button>
            <button className="ksg-button" disabled={busy} onClick={() => draft("rename", selected.parent_id)}><Pencil size={14} /> Карточка</button>
            <button className="ksg-button" disabled={busy} onClick={() => draft("move", selected.parent_id)}>Переместить</button>
            <button className="ksg-button" disabled={busy || selectedPosition <= 0} onClick={() => step(-1)} aria-label="Выше"><ArrowUp size={14} /></button>
            <button className="ksg-button" disabled={busy || selectedPosition >= siblings.length - 1} onClick={() => step(1)} aria-label="Ниже"><ArrowDown size={14} /></button>
            <button className="ksg-button" disabled={busy} onClick={() => draft("copy", selected.parent_id)}><Copy size={14} /> Копировать ветвь</button>
            <button className="ksg-button" disabled={busy} onClick={() => void save(`/${selected.id}/archive`, "PATCH",
              { archived: true, version: selected.version })}><Archive size={14} /> В архив</button>
          </>}
          {taskEditable && <button className="ksg-button" onClick={() => onNewTask(selected.id)}><Plus size={14} /> Работа</button>}
        </div>
      )}
      {!showArchive && edit && (
        <form className="registry-form" onSubmit={submit}>
          <h3>{edit.kind === "new" ? "Новый элемент ИСР" : edit.kind === "rename" ? "Карточка ИСР"
            : edit.kind === "move" ? "Перенос ветви" : "Копирование ветви"}</h3>
          {(edit.kind === "new" || edit.kind === "rename") && (
            <label>Название <input maxLength={200} required value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></label>
          )}
          {edit.kind === "new" && (
            <label>Количество <input type="number" min={1} max={50} required value={edit.count} onChange={(e) => setEdit({ ...edit, count: Number(e.target.value) })} /></label>
          )}
          {edit.kind === "rename" && (
            <label>Код <input maxLength={40} required value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></label>
          )}
          {edit.kind === "copy" && (
            <label>График
              <select value={edit.target ?? ""} onChange={(e) => {
                setTargets(null);
                setEdit({ ...edit, target: e.target.value || null, parent: null });
              }}>
                {graphs.map((graph) => <option key={graph.id ?? "primary"} value={graph.id ?? ""}>{graph.code} · {graph.name}</option>)}
              </select>
            </label>
          )}
          {(edit.kind === "move" || edit.kind === "copy") && (
            <label>Родительский элемент
              <select value={edit.parent ?? ""} onChange={(e) => setEdit({ ...edit, parent: e.target.value || null })}>
                <option value="">Верхний уровень</option>
                {possibleParents.map(({ node, code }) => <option key={node.id} value={node.id}>{code} · {node.name}</option>)}
              </select>
            </label>
          )}
          <div className="registry-actions">
            <button type="submit" className="ksg-primary" disabled={busy}>Сохранить</button>
            <button type="button" className="ksg-button" disabled={busy} onClick={() => setEdit(null)}>Отмена</button>
          </div>
        </form>
      )}
      {!(showArchive && !archivedNodes.length) && <div className="registry-table">
        <table className="wbs-grid">
          <thead><tr><th>Элемент или работа</th><th>Прогноз начала</th><th>Прогноз окончания</th><th>Работ</th></tr></thead>
          <tbody>
            {showArchive ? archivedNodes.map((node) => (
              <tr key={node.id}>
                <td>{node.code} · {node.name}</td>
                <td colSpan={3}>{editable && !archivedIds.has(node.parent_id ?? "") && (
                  <button className="ksg-button" disabled={busy} onClick={() => void save(`/${node.id}/archive`, "PATCH",
                    { archived: false, version: node.version })}><RotateCcw size={14} /> Восстановить ветвь</button>
                )}</td>
              </tr>
            )) : <>
              {structure.filter((row) => !row.parents.some((parent) => collapsed.has(parent))).flatMap(({ node, code, level }) => {
                const total = forecast.get(node.id);
                const attached = groups.get(node.id) ?? [];
                const hasChildren = attached.length > 0 || activeParents.has(node.id);
                return [
                  <tr className={selectedId === node.id ? "wbs-selected" : undefined} key={node.id}>
                    <td><div className="wbs-title" style={{ paddingInlineStart: level * 16 }}>
                      <button className="ksg-icon" type="button" disabled={!hasChildren} onClick={() => flip(node.id)}
                        aria-label={collapsed.has(node.id) ? "Развернуть" : "Свернуть"} aria-expanded={!collapsed.has(node.id)}>
                        {collapsed.has(node.id) ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                      </button>
                      <button className="wbs-label" type="button" aria-pressed={selectedId === node.id}
                        onClick={() => { setSelectedId(node.id); setEdit(null); }}>{code} · {node.name}</button>
                    </div></td>
                    <td>{total?.start ? dateLabel(total.start) : "—"}</td>
                    <td>{total?.end ? dateLabel(total.end) : "—"}</td>
                    <td>{total?.count ?? 0}</td>
                  </tr>,
                  ...(collapsed.has(node.id) ? [] : attached.map((task) => (
                    <tr key={task.id}>
                      <td><button className="wbs-task-link" style={{ marginInlineStart: (level + 1) * 16 }}
                        type="button" onClick={() => onOpenTask(task)}>{task.code} · {task.title}</button></td>
                      <td>{dateLabel(task.start_date)}</td><td>{dateLabel(task.end_date)}</td><td />
                    </tr>
                  ))),
                ];
              })}
              {!!groups.get(null)?.length && <>
                <tr><td colSpan={4}><strong>Работы без элемента ИСР</strong></td></tr>
                {groups.get(null)?.map((task) => (
                  <tr key={task.id}>
                    <td><button className="wbs-task-link" type="button" onClick={() => onOpenTask(task)}>{task.code} · {task.title}</button></td>
                    <td>{dateLabel(task.start_date)}</td><td>{dateLabel(task.end_date)}</td><td />
                  </tr>
                ))}
              </>}
            </>}
          </tbody>
        </table>
      </div>}
      {showArchive && !archivedNodes.length && <p className="ksg-empty">В архиве ИСР нет ветвей.</p>}
      {!showArchive && !structure.length && !tasks.length && <p className="ksg-empty">Структура работ пуста.</p>}
    </section>
  );
}

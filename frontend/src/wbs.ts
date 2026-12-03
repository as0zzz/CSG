import { Task, WbsNode } from "./schedule";

export type WbsRow = { node: WbsNode; code: string; level: number; parents: string[] };

export function activeWbsRows(nodes: WbsNode[]): WbsRow[] {
  const children = new Map<string | null, WbsNode[]>();
  const ordered = [...nodes].sort((a, b) => a.position - b.position || a.code.localeCompare(b.code, "ru"));
  for (const node of ordered) {
    if (node.archived_at) continue;
    const peers = children.get(node.parent_id) ?? [];
    peers.push(node);
    children.set(node.parent_id, peers);
  }
  const rows: WbsRow[] = [];
  function walk(parentId: string | null, code: string, parents: string[]) {
    for (const node of children.get(parentId) ?? []) {
      const path = code ? `${code}.${node.code}` : node.code;
      rows.push({ node, code: path, level: parents.length, parents });
      walk(node.id, path, [...parents, node.id]);
    }
  }
  walk(null, "", []);
  return rows;
}

export function wbsForecast(rows: WbsRow[], tasks: Task[]) {
  const groups = new Map<string | null, Task[]>();
  const live = new Set(rows.map(({ node }) => node.id));
  for (const task of tasks) {
    const id = task.wbs_id && live.has(task.wbs_id) ? task.wbs_id : null;
    const group = groups.get(id) ?? [];
    group.push(task);
    groups.set(id, group);
  }
  const forecast = new Map<string, { count: number; start: string; end: string }>();
  for (const { node } of [...rows].reverse()) {
    const total = forecast.get(node.id) ?? { count: 0, start: "", end: "" };
    for (const task of groups.get(node.id) ?? []) {
      total.count++;
      if (!total.start || task.start_date < total.start) total.start = task.start_date;
      if (task.end_date > total.end) total.end = task.end_date;
    }
    forecast.set(node.id, total);
    if (node.parent_id && total.count) {
      const parent = forecast.get(node.parent_id) ?? { count: 0, start: "", end: "" };
      parent.count += total.count;
      if (!parent.start || total.start < parent.start) parent.start = total.start;
      if (total.end > parent.end) parent.end = total.end;
      forecast.set(node.parent_id, parent);
    }
  }
  return { groups, forecast };
}

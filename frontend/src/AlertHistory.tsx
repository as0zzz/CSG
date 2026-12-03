import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, graphPath } from "./api";
import { Alert, AlertEvaluation } from "./schedule";

type Occurrence = {
  id: number;
  level: Alert["level"];
  message: string;
  opened_at: string;
  resolved_at: string | null;
};
type Page = { items: Occurrence[]; next_before: number | null };
const levels: Record<Alert["level"], string> = {
  critical: "Критично",
  warning: "Предупреждение",
  info: "Информация",
};

export default function AlertHistory({
  projectId,
  graphId,
  timezone,
  onEvaluation,
}: {
  projectId: string;
  graphId: string | null;
  timezone?: string;
  onEvaluation: (projectId: string, graphId: string | null, evaluation: AlertEvaluation) => void;
}) {
  const [page, setPage] = useState<Page>({ items: [], next_before: null });
  const [request, setRequest] = useState<{ before: number | null }>({ before: null });
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const path = `/projects/${projectId}/alerts/history`;
    const { before } = request;
    const response = before === null
      ? api(graphPath(`${path}/refresh`, graphId), "POST")
      : api(graphPath(`${path}?before=${before}`, graphId));
    response
      .then((result: Page & AlertEvaluation) => {
        if (!active) return;
        if (before === null) {
          setPage({ items: result.items, next_before: result.next_before });
          onEvaluation(projectId, graphId, { alerts: result.alerts, alerts_meta: result.alerts_meta });
        } else {
          setPage((current) => ({ items: [...current.items, ...result.items], next_before: result.next_before }));
        }
      })
      .catch((reason: Error) => { if (active) setError(reason.message); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [projectId, graphId, onEvaluation, request]);

  function load(before: number | null) {
    setError("");
    setBusy(true);
    setRequest({ before });
  }

  const formatDate = (date: string) => new Date(date).toLocaleString("ru-RU", {
    timeZone: timezone, dateStyle: "short", timeStyle: "short",
  });

  return (
    <details className="alert-history">
      <summary>История алертов</summary>
      <div className="alert-history-content">
        <div>
          <button className="ksg-button" disabled={busy} onClick={() => load(null)}>
            <RefreshCw size={15} /> Проверить и обновить
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        {busy && <p role="status">Загрузка истории…</p>}
        {!busy && !error && !page.items.length && <p>В истории пока нет алертов.</p>}
        {page.items.map((item) => (
          <div className={`alert-card alert-${item.level}`} key={item.id}>
            <div className="alert-body">
              <div className="alert-level">{levels[item.level]} · {item.resolved_at ? "Закрыт" : "Активен"}</div>
              <div className="alert-message">{item.message}</div>
              <div className="alert-meta">
                Обнаружен {formatDate(item.opened_at)}
                {item.resolved_at && ` · Закрыт ${formatDate(item.resolved_at)}`}
              </div>
            </div>
          </div>
        ))}
        {page.next_before !== null && (
          <button className="ksg-button" disabled={busy} onClick={() => load(page.next_before)}>
            Показать более ранние
          </button>
        )}
      </div>
    </details>
  );
}

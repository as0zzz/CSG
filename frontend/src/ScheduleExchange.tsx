import { useState } from "react";
import { Download, FileSpreadsheet, FileText, Upload } from "lucide-react";
import { graphPath } from "./api";

type Props = {
  projectId: string;
  graphId: string | null;
  editable: boolean;
  onImported: () => Promise<void>;
};

type ImportPreview = {
  applied: boolean;
  format: string;
  total_rows: number;
  create_count: number;
  update_count: number;
  wbs_count: number;
  errors: { row: number; code: string; message: string }[];
  preview_rows: {
    row: number;
    code: string;
    title: string;
    start_date: string;
    duration_days: number;
    action: "create" | "update";
  }[];
};

export default function ScheduleExchange({ projectId, graphId, editable, onImported }: Props) {
  const [format, setFormat] = useState<"xlsx" | "xer">("xlsx");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [resultMsg, setResultMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const exportUrl = (kind: "xlsx" | "pdf" | "xer", template = false) => {
    const base = `/api/projects/${projectId}/exchange/export/${kind}${template ? "?template=true" : ""}`;
    return graphPath(base, graphId);
  };

  async function runImport(apply: boolean) {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    setResultMsg("");
    try {
      const form = new FormData();
      form.append("file", file);
      const base = `/api/projects/${projectId}/exchange/import/${format}?apply=${apply ? "true" : "false"}`;
      const response = await fetch(graphPath(base, graphId), {
        method: "POST",
        credentials: "same-origin",
        body: form,
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || "Ошибка обработки файла");
      }
      if (!apply) {
        setPreview(data as ImportPreview);
      } else {
        setPreview(null);
        setFile(null);
        setResultMsg(`Импорт завершён (${data.format.toUpperCase()}): создано ${data.created}, обновлено ${data.updated}.`);
        await onImported();
      }
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="schedule-registry">
      <div className="registry-toolbar">
        <h2>Импорт и экспорт графика</h2>
      </div>

      {error && <p role="alert">{error}</p>}
      {resultMsg && <p role="status"><strong>{resultMsg}</strong></p>}

      <div className="registry-form">
        <h3>Экспорт</h3>
        <div className="registry-actions">
          <a className="ksg-primary" href={exportUrl("xlsx")} download>
            <FileSpreadsheet size={16} /> Выгрузить XLSX
          </a>
          <a className="ksg-button" href={exportUrl("xlsx", true)} download>
            <Download size={16} /> Шаблон XLSX для редактирования
          </a>
          <a className="ksg-button" href={exportUrl("pdf")} download>
            <FileText size={16} /> Выгрузить PDF-отчёт
          </a>
          <a className="ksg-button" href={exportUrl("xer")} download>
            <Download size={16} /> Экспорт Primavera XER
          </a>
        </div>
      </div>

      {editable && (
        <div className="registry-form" style={{ marginTop: "12px" }}>
          <h3>Импорт с предпросмотром</h3>
          <label>
            Формат файла
            <select
              value={format}
              onChange={(e) => {
                setFormat(e.target.value as "xlsx" | "xer");
                setPreview(null);
                setError("");
              }}
            >
              <option value="xlsx">Excel (XLSX)</option>
              <option value="xer">Primavera P6 (XER)</option>
            </select>
          </label>
          <label>
            Файл ({format === "xlsx" ? ".xlsx" : ".xer"})
            <input
              type="file"
              accept={format === "xlsx" ? ".xlsx" : ".xer"}
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setPreview(null);
                setError("");
                setResultMsg("");
              }}
            />
          </label>
          <div className="registry-actions">
            <button
              type="button"
              className="ksg-primary"
              disabled={!file || busy}
              onClick={() => void runImport(false)}
            >
              <Upload size={16} /> Проверить файл
            </button>
            {preview && (
              <button
                type="button"
                className="ksg-button"
                disabled={busy}
                onClick={() => {
                  setPreview(null);
                  setFile(null);
                }}
              >
                Отменить
              </button>
            )}
          </div>
        </div>
      )}

      {preview && (
        <div className="baseline-comparison" style={{ marginTop: "12px" }}>
          <h3>
            Предпросмотр ({preview.format.toUpperCase()}): строк {preview.total_rows}, новых {preview.create_count},
            обновляемых {preview.update_count}, узлов ИСР {preview.wbs_count}
          </h3>

          {preview.errors.length > 0 && (
            <div className="registry-table" style={{ marginBottom: "12px" }}>
              <h4>Журнал ошибок ({preview.errors.length})</h4>
              <table>
                <thead>
                  <tr>
                    <th>Строка</th>
                    <th>Код</th>
                    <th>Ошибка</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.errors.map((err, i) => (
                    <tr key={i}>
                      <td>{err.row}</td>
                      <td>{err.code || "—"}</td>
                      <td>{err.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {preview.preview_rows.length > 0 && (
            <div className="registry-table">
              <table>
                <thead>
                  <tr>
                    <th>Строка</th>
                    <th>Действие</th>
                    <th>Код</th>
                    <th>Название</th>
                    <th>Начало</th>
                    <th>Длительность</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.preview_rows.map((row) => (
                    <tr key={`${row.row}-${row.code}`}>
                      <td>{row.row}</td>
                      <td>{row.action === "create" ? "Создание" : "Обновление"}</td>
                      <td><strong>{row.code}</strong></td>
                      <td>{row.title}</td>
                      <td>{row.start_date}</td>
                      <td>{row.duration_days} дн.</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {preview.errors.length === 0 && preview.total_rows > 0 && (
            <div className="registry-actions" style={{ marginTop: "12px" }}>
              <button
                type="button"
                className="ksg-primary"
                disabled={busy}
                onClick={() => void runImport(true)}
              >
                Применить импорт в базу
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

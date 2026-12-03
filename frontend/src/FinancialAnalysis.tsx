import { useEffect, useState } from "react";
import { api, graphPath } from "./api";
import { day } from "./schedule";

type Props = { projectId: string; graphId: string | null; refresh?: unknown; compact?: boolean };
type Line = "pv" | "ev" | "ac";
type Point = { date: string; pv: number | null; ev: number | null; ac: number | null };
type Report = {
  as_of: string; baseline_name: string | null; points: Point[];
  summary: Point & {
    missing: Record<Line, number>; complete: Record<Line, boolean>;
    sv: number | null; cv: number | null; spi: number | null; cpi: number | null;
  };
};
const lines: { key: Line; name: string; color: string }[] = [
  { key: "pv", name: "Плановая стоимость (PV)", color: "#2563eb" },
  { key: "ev", name: "Освоенный объём (EV)", color: "#168044" },
  { key: "ac", name: "Фактические затраты (AC)", color: "#c73436" },
];
const currency = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB" });
const axisMoney = new Intl.NumberFormat("ru-RU", { notation: "compact", maximumFractionDigits: 1 });
const ratio = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const dateFormat = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const formatDate = (value: string) => dateFormat.format(new Date(`${value}T00:00:00Z`));
const amount = (value: number | null) => value === null ? "—" : currency.format(value);

function FinancialChart({ points }: { points: Point[] }) {
  const first = day(points[0].date);
  const span = Math.max(1, day(points[points.length - 1].date) - first);
  let max = 1;
  for (const point of points) max = Math.max(max, point.pv ?? 0, point.ev ?? 0, point.ac ?? 0);
  return (
    <figure className="scurve-box">
      <svg viewBox="0 0 760 235" className="scurve-svg" role="img" aria-label="График накопительной стоимости">
        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => {
          const height = 190 - fraction * 165;
          return <g key={fraction}>
            <line x1="72" y1={height} x2="740" y2={height} stroke="#e2e8f0" strokeDasharray="3 3" />
            <text x="66" y={height + 4} textAnchor="end" fontSize="10" fill="#64748b">{axisMoney.format(max * fraction)}</text>
          </g>;
        })}
        {lines.map(({ key, color }) => {
          const parts = points.filter((point) => point[key] !== null);
          const coords = parts.map((point) => ({
            x: 72 + 668 * (day(point.date) - first) / span,
            y: 190 - ((point[key] ?? 0) / max) * 165,
          }));
          const last = coords.at(-1);
          return <g key={key}>
            <polyline fill="none" stroke={color} strokeWidth="2.5"
              points={coords.map(({ x, y }) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ")} />
            {last && <circle cx={last.x} cy={last.y} r="3" fill={color} />}
          </g>;
        })}
        <text x="72" y="214" fontSize="11" fill="#64748b">{formatDate(points[0].date)}</text>
        <text x="740" y="214" fontSize="11" textAnchor="end" fill="#64748b">{formatDate(points[points.length - 1].date)}</text>
      </svg>
      <figcaption className="scurve-legend">
        {lines.map(({ key, name, color }) => <span key={key}><i style={{ background: color }} />{name}</span>)}
      </figcaption>
    </figure>
  );
}

export default function FinancialAnalysis({ projectId, graphId, refresh, compact }: Props) {
  const [asOf, setAsOf] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    const path = `/projects/${projectId}/financials${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ""}`;
    api(graphPath(path, graphId)).then((result: Report) => { if (active) setReport(result); })
      .catch((reason: Error) => { if (active) setError(reason.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [projectId, graphId, asOf, refresh]);

  return (
    <section className={compact ? "financial-view compact" : "schedule-registry financial-view"}>
      <div className="registry-toolbar">
        {!compact && <h2>Стоимость и освоенный объём</h2>}
        <label>На дату <input type="date" value={asOf || report?.as_of || ""} onChange={(event) => {
          if (event.target.value) setAsOf(event.target.value);
        }} /></label>
      </div>
      {error && <p role="alert">{error}</p>}
      {loading && <p role="status">Загрузка финансового отчёта…</p>}
      {report && !loading && !error && <>
        <p>{report.baseline_name ? `БП-1 · ${report.baseline_name}` : "Для расчёта плановой стоимости и освоенного объёма назначьте БП-1."}</p>
        <div className="financial-totals">
          {lines.map(({ key, name }) => <div key={key}>
            <span>{name}</span><strong>{amount(report.summary[key])}</strong>
            {report.summary.missing[key] > 0 && <small>Без расчёта у работ: {report.summary.missing[key]}</small>}
          </div>)}
        </div>
        <div className="financial-ratios">
          <span>Отклонение по срокам (SV) <b>{amount(report.summary.sv)}</b></span>
          <span>Отклонение по стоимости (CV) <b>{amount(report.summary.cv)}</b></span>
          <span>Индекс сроков (SPI) <b>{report.summary.spi === null ? "—" : ratio.format(report.summary.spi)}</b></span>
          <span>Индекс стоимости (CPI) <b>{report.summary.cpi === null ? "—" : ratio.format(report.summary.cpi)}</b></span>
        </div>
        {report.points.some((point) => lines.some(({ key }) => point[key] !== null))
          ? <FinancialChart points={report.points} />
          : <p className="ksg-empty">Для кривых пока нет учтённых данных.</p>}
      </>}
    </section>
  );
}

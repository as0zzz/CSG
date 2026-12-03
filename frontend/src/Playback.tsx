import { useEffect, useState } from "react";
import { History, Pause, Play, RefreshCw } from "lucide-react";
import { api, graphPath } from "./api";

type Frame = { id: string; timestamp: number; action: string };
type FrameTask = {
  id: string;
  code: string;
  title: string;
  start_date: string;
  duration_days: number;
  pk_start?: number | null;
  pk_end?: number | null;
  progress_pct?: number | null;
};
type Snapshot = Frame & { tasks: FrameTask[] };

function formatChainage(meters: number) {
  return `${Math.floor(meters / 100)}+${String(meters % 100).padStart(2, "0")}`;
}

export default function Playback({
  projectId,
  graphId,
  actionNames,
}: {
  projectId: string;
  graphId: string | null;
  actionNames: Record<string, string>;
}) {
  const [frames, setFrames] = useState<Frame[] | null>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [revision, setRevision] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [listError, setListError] = useState("");
  const [frameError, setFrameError] = useState("");
  const path = `/projects/${projectId}/playback/snapshots`;

  useEffect(() => {
    let active = true;
    api(graphPath(path, graphId))
      .then((items: Frame[]) => {
        if (active) setFrames(items);
      })
      .catch((error: Error) => {
        if (active) setListError(error.message);
      });
    return () => { active = false; };
  }, [path, graphId, revision]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    api(graphPath(`${path}/${encodeURIComponent(selectedId)}`, graphId))
      .then((item: Snapshot) => {
        if (active) setSnapshot(item);
      })
      .catch((error: Error) => {
        if (!active) return;
        setPlaying(false);
        setFrameError(error.message);
      });
    return () => { active = false; };
  }, [path, graphId, selectedId, revision]);

  useEffect(() => {
    if (!playing || !frames || snapshot?.id !== selectedId) return;
    const index = frames.findIndex((frame) => frame.id === selectedId);
    const next = frames[index + 1];
    const timer = setTimeout(() => {
      if (next) setSelectedId(next.id);
      else setPlaying(false);
    }, 1500);
    return () => clearTimeout(timer);
  }, [playing, frames, selectedId, snapshot]);

  function refresh() {
    setPlaying(false);
    setFrames(null);
    setSelectedId("");
    setSnapshot(null);
    setFrameError("");
    setListError("");
    setRevision((value) => value + 1);
  }

  function selectFrame(id: string) {
    if (frameError && selectedId === id) setRevision((value) => value + 1);
    setFrameError("");
    setSelectedId(id);
  }

  const current = snapshot?.id === selectedId ? snapshot : null;

  return (
    <section className="playback-page">
      <div className="playback-header">
        <History size={20} />
        <div><h2>Плейбэк изменений графика</h2></div>
        <div className="playback-controls">
          <button className="ksg-button" onClick={refresh}>
            <RefreshCw size={15} /> Обновить
          </button>
          <button
            className="ksg-primary"
            disabled={!frames || frames.length < 2}
            onClick={() => {
              if (!frames?.length) return;
              if (!playing && (!selectedId || selectedId === frames[frames.length - 1].id)) {
                selectFrame(frames[0].id);
              } else if (!playing && frameError) {
                selectFrame(selectedId);
              }
              setPlaying(!playing);
            }}
          >
            {playing ? <Pause size={15} /> : <Play size={15} />}
            {playing ? "Пауза" : "Воспроизвести"}
          </button>
        </div>
      </div>
      <div className="playback-timeline">
        {frames?.map((frame, index) => (
          <button
            key={frame.id}
            className={`snap-dot ${selectedId === frame.id ? "active" : ""}`}
            aria-pressed={selectedId === frame.id}
            title={`${actionNames[frame.action] ?? frame.action} · ${new Date(frame.timestamp * 1000).toLocaleString("ru-RU")}`}
            onClick={() => {
              setPlaying(false);
              selectFrame(frame.id);
            }}
          >
            <span className="snap-idx">{index + 1}</span>
          </button>
        ))}
        {frames?.length === 0 && <span className="ksg-empty">В истории пока нет снимков графика</span>}
      </div>
      {(listError || frameError) && <p role="alert">{listError || frameError}</p>}
      {((!frames && !listError) || (selectedId && !current && !frameError)) &&
        <p role="status">Загрузка истории графика…</p>}
      {current && (
        <div className="playback-snapshot">
          <div className="snap-meta">
            <b>{actionNames[current.action] ?? current.action}</b>
            {" · "}{new Date(current.timestamp * 1000).toLocaleString("ru-RU")}
          </div>
          <table className="snap-table">
            <thead>
              <tr><th>Код</th><th>Работа</th><th>ПК</th><th>Начало</th><th>Дней</th><th>Прогресс</th></tr>
            </thead>
            <tbody>
              {current.tasks.map((task) => (
                <tr key={task.id}>
                  <td><b>{task.code}</b></td>
                  <td>{task.title}</td>
                  <td>{task.pk_start != null && task.pk_end != null
                    ? `${formatChainage(task.pk_start)}–${formatChainage(task.pk_end)}`
                    : "—"}</td>
                  <td>{task.start_date}</td>
                  <td>{task.duration_days}</td>
                  <td>{task.progress_pct == null ? "—" : `${task.progress_pct}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

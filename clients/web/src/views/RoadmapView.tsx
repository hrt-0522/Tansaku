import { useState } from "react";
import { api, type Roadmap, type RoadmapItem, type RoadmapStep } from "../api";
import { Loc } from "../components/Loc";
import { Status, useAsync } from "../useAsync";
import { useProgress } from "../useProgress";
import { entryLabel } from "../entryKinds";

// ロードマップの数の名前（docs/design/roadmap.md）。知らないものはそのまま出す
const METRIC: Record<string, string> = {
  functions: "関数",
  modules: "モジュール",
  reach: "届く関数",
  new: "新しく覆う",
  entries: "入口",
  callers: "呼ぶ元",
  distance: "入口からの深さ",
};

const folder = (file: string) => file.replace(/[^/]*$/, "") || "./";

export function RoadmapView({ mapId, onFlow }: { mapId: string; onFlow: (entry: string) => void }) {
  const s = useAsync(() => api.roadmap(mapId), [mapId]);
  const [full, setFull] = useState<Roadmap>();
  const [opened, setOpened] = useState<string[]>([]);
  // 読んだ印はサーバーに残す（Issue #115。鍵 roadmap.read）。前のブラウザの記録は一度だけ移す。
  const [read, setRead, saveError] = useProgress<string[]>(mapId, "roadmap.read", `tansaku:read:${mapId}`, []);
  const toggle = (id: string) => setRead((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  const more = async (id: string) => {
    if (!full) setFull(await api.roadmap(mapId, true));
    setOpened((o) => [...o, id]);
  };
  return (
    <Status s={s}>
      {(r) => (
        <>
          <div className="view-head">
            <h1>入口のえらび方</h1>
            {saveError && <p className="error small">{saveError}</p>}
            <p className="muted">
              少ない入口で、多くの関数を読めるように並べた順番です。代表の入口で、入口から届く関数 {r.reachable} のうち{" "}
              {r.covered} を覆います。テスト・見本・スパイクは外しています。
            </p>
          </div>
          <div className="progress">
            <span>進み具合</span>
            <div className="bar">
              <div style={{ width: `${(read.length / Math.max(r.steps.length, 1)) * 100}%` }} />
            </div>
            <span>
              {read.length} / {r.steps.length} ステップ
            </span>
          </div>
          {r.steps.map((step) => {
            const all = opened.includes(step.id) ? full?.steps.find((x) => x.id === step.id) : undefined;
            return (
              <Step
                key={step.id}
                step={all ?? step}
                read={read.includes(step.id)}
                onRead={() => toggle(step.id)}
                onFlow={onFlow}
                onMore={() => void more(step.id)}
              />
            );
          })}
        </>
      )}
    </Status>
  );
}

type StepProps = { step: RoadmapStep; read: boolean; onRead: () => void; onFlow: (e: string) => void; onMore: () => void };

function Step({ step, read, onRead, onFlow, onMore }: StepProps) {
  return (
    <section className="card">
      <div className="card-title">
        <span className="mono step-no">{step.order}</span>
        <h2>{step.title}</h2>
        <label className="small muted check">
          <input type="checkbox" checked={read} onChange={onRead} /> 読んだ
        </label>
      </div>
      <p className="why">{step.why}</p>
      <p className="how small muted">{step.how}</p>
      {step.items.length === 0 && <p className="small muted">このステップに出すものはありません。</p>}
      <ul className="items">
        {step.items.map((it) => (
          <Item key={`${it.order}-${it.node_id}`} step={step.id} it={it} onFlow={onFlow} />
        ))}
      </ul>
      {step.omitted > 0 && (
        <button className="more" onClick={onMore}>
          ほか {step.omitted} 件を見る
        </button>
      )}
    </section>
  );
}

function Item({ step, it, onFlow }: { step: string; it: RoadmapItem; onFlow: (e: string) => void }) {
  const metrics = Object.entries(it.metrics)
    .map(([k, v]) => `${METRIC[k] ?? k} ${v}`)
    .join(" · ");
  if (step === "overview")
    // まとまりはフォルダで見せる。__init__.py の 1 行目を指しても読むものが無い
    return (
      <li>
        <span className="item-label mono">{folder(it.file)}</span>
        <span className="small muted">{it.node_id}</span>
        <span className="small muted metrics">{metrics}</span>
      </li>
    );
  const entry = step === "entries" ? it.node_id : it.target;
  const [title, ...rest] = it.label.split("  ");
  return (
    <li>
      <span className="item-text">
        <span className="item-label">{rest.length ? entryLabel(title) : it.node_id.split(".").slice(-2).join(".")}</span>
        <span className="mono small muted wrap">{it.node_id}</span>
      </span>
      <Loc file={it.file} line={it.line} />
      <span className="small muted metrics">{metrics}</span>
      {entry && (
        <button className="linklike small" onClick={() => onFlow(entry)}>
          流れを読む
        </button>
      )}
    </li>
  );
}

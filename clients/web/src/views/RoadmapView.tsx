import { useState } from "react";
import { api } from "../api";
import { Loc } from "../components/Loc";
import { Status, useAsync } from "../useAsync";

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

const key = (mapId: string) => `tansaku:read:${mapId}`;

export function RoadmapView({ mapId, onFlow }: { mapId: string; onFlow: (entry: string) => void }) {
  const s = useAsync(() => api.roadmap(mapId), [mapId]);
  const [read, setRead] = useState<string[]>(() => JSON.parse(localStorage.getItem(key(mapId)) ?? "[]"));
  const toggle = (id: string) => {
    const next = read.includes(id) ? read.filter((x) => x !== id) : [...read, id];
    setRead(next);
    localStorage.setItem(key(mapId), JSON.stringify(next));
  };
  return (
    <Status s={s}>
      {(r) => (
        <>
          <div className="view-head">
            <h1>読み方ロードマップ</h1>
            <p className="muted">
              地図の数字から、プログラムが決まった手順で選んだ読む順番です。代表の入口で、入口から届く関数 {r.reachable} のうち{" "}
              {r.covered} を覆います。
            </p>
          </div>
          <div className="progress">
            <span>進み具合</span>
            <div className="bar">
              <div style={{ width: `${(read.length / Math.max(r.steps.length, 1)) * 100}%` }} />
            </div>
            <span>
              {read.length} / {r.steps.length} 段
            </span>
          </div>
          {r.steps.map((step) => (
            <section key={step.id} className="card">
              <div className="card-title">
                <span className="mono step-no">{step.order}</span>
                <h2>{step.title}</h2>
                <label className="small muted check">
                  <input type="checkbox" checked={read.includes(step.id)} onChange={() => toggle(step.id)} /> 読んだ
                </label>
              </div>
              <p className="why">{step.why}</p>
              <p className="how small muted">{step.how}</p>
              <ul className="items">
                {step.items.map((it) => (
                  <li key={`${it.order}-${it.node_id}`}>
                    <span className="item-label">{it.label}</span>
                    <Loc file={it.file} line={it.line} />
                    <span className="small muted metrics">
                      {Object.entries(it.metrics)
                        .map(([k, v]) => `${METRIC[k] ?? k} ${v}`)
                        .join(" · ")}
                    </span>
                    {(step.id === "entries" || it.target) && (
                      <button className="linklike small" onClick={() => onFlow(step.id === "entries" ? it.node_id : it.target!)}>
                        流れを読む
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {step.omitted > 0 && <p className="small muted">ほか {step.omitted} 件</p>}
            </section>
          ))}
        </>
      )}
    </Status>
  );
}

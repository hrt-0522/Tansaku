import { useMemo, useState } from "react";
import { api, type FlowRow, type FlowView as Flow } from "../api";
import { Loc } from "../components/Loc";
import { buildFlowTree } from "../flowTree";
import type { Zoom } from "../route";
import { Status, useAsync } from "../useAsync";

const KIND: Record<string, string> = { calls: "呼ぶ", depends: "依存", references: "使う", decorated_by: "飾り" };
const STATUS: Record<string, string> = { unresolved: "結べない", candidate: "候補", external: "外" };

const ZOOMS: { z: Zoom; label: string; ready: boolean }[] = [
  { z: 1, label: "段 1 サービス", ready: false },
  { z: 2, label: "段 2 関数", ready: true },
  { z: 3, label: "段 3 変数", ready: false },
];

function Target({ row, flow }: { row: FlowRow; flow: Flow }) {
  if (row.dst) {
    const n = flow.nodes[row.dst];
    return <span className="mono strong">{row.dst.split(".").slice(-2).join(".") || n?.name}</span>;
  }
  return <span className="mono">「{row.raw}」</span>;
}

export function FlowView(props: { mapId: string; entry?: string; zoom: Zoom; onZoom: (z: Zoom) => void; onPick: () => void }) {
  if (!props.entry) {
    return (
      <div className="view-head">
        <h1>処理フローの追跡</h1>
        <p className="muted">入口を選ぶと、そこからの流れを出します。</p>
        <button className="secondary" onClick={props.onPick}>
          エントリーポイントから選ぶ
        </button>
      </div>
    );
  }
  return <FlowBody {...props} entry={props.entry} />;
}

function FlowBody({ mapId, entry, zoom, onZoom }: { mapId: string; entry: string; zoom: Zoom; onZoom: (z: Zoom) => void }) {
  const s = useAsync(() => api.flow(mapId, entry), [mapId, entry]);
  const [showExternal, setShowExternal] = useState(false);
  return (
    <Status s={s}>
      {(flow) => <FlowTree flow={flow} zoom={zoom} onZoom={onZoom} showExternal={showExternal} setShowExternal={setShowExternal} />}
    </Status>
  );
}

function FlowTree(p: { flow: Flow; zoom: Zoom; onZoom: (z: Zoom) => void; showExternal: boolean; setShowExternal: (b: boolean) => void }) {
  const { flow } = p;
  const lines = useMemo(() => buildFlowTree(flow.entry.id, flow.rows), [flow]);
  const external = lines.filter((l) => l.row.status === "external").length;
  const shown = p.showExternal ? lines : lines.filter((l) => l.row.status !== "external");
  return (
    <>
      <div className="flow-head">
        <div>
          <span className="small muted">入口</span>
          <h1 className="mono">{flow.entry.id}</h1>
          <Loc file={flow.entry.file} line={flow.entry.line} />
        </div>
        <div className="segmented" role="group" aria-label="段">
          {ZOOMS.map((z) => (
            <button
              key={z.z}
              aria-pressed={p.zoom === z.z}
              disabled={!z.ready}
              title={z.ready ? undefined : "準備中"}
              onClick={() => p.onZoom(z.z)}
            >
              {z.label}
            </button>
          ))}
        </div>
      </div>
      <div className="chips">
        <span className="pill">
          つながり {lines.length}（出している {shown.length}）
        </span>
        {external > 0 && (
          <button className="chip" aria-pressed={p.showExternal} onClick={() => p.setShowExternal(!p.showExternal)}>
            外の呼び出し {external} を{p.showExternal ? "畳む" : "開く"}
          </button>
        )}
      </div>
      <div className="flow">
        {shown.map((l, i) => {
          const src = flow.nodes[l.row.src];
          return (
            <div key={i} className={`flow-row ${l.row.status}`} style={{ paddingLeft: 16 + l.indent * 24 }}>
              <span className={`kind ${l.row.kind}`}>{KIND[l.row.kind] ?? l.row.kind}</span>
              <Target row={l.row} flow={flow} />
              {l.row.status !== "resolved" && (
                <span className={`mark ${l.row.status}`}>
                  {STATUS[l.row.status] ?? l.row.status}
                  {l.row.reason ? ` · ${l.row.reason}` : ""}
                </span>
              )}
              {l.row.origin === "llm" && <span className="pill ai">AI の候補</span>}
              <span className="spacer" />
              {src && <Loc file={src.file} line={l.row.line} />}
            </div>
          );
        })}
        {shown.length === 0 && <p className="muted small pad">この入口から出るつながりはありません。</p>}
      </div>
    </>
  );
}

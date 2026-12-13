import { useContext, useMemo, useState } from "react";
import { api, type FlowRow, type FlowView as Flow } from "../api";
import { EntryPicker } from "../components/EntryPicker";
import { Loc, OpenCode } from "../components/Loc";
import { buildFlowTree } from "../flowTree";
import type { Zoom } from "../route";
import { Status, useAsync } from "../useAsync";

const KIND: Record<string, string> = { calls: "呼ぶ", depends: "依存", references: "使う", decorated_by: "飾り" };
const STATUS: Record<string, string> = { unresolved: "結べない", candidate: "候補", external: "外" };

const ZOOMS: { z: Zoom; label: string; ready: boolean; note: string }[] = [
  { z: 1, label: "段 1 サービス", ready: true, note: "層をまたぐ呼び出しだけ。同じ層の中は飛ばして、経由した点を出します" },
  { z: 2, label: "段 2 関数", ready: true, note: "流れの中の関数の呼び出しを全部" },
  { z: 3, label: "段 3 変数", ready: false, note: "準備中" },
];

const short = (id: string) => id.split(".").slice(-2).join(".");

function Target({ row }: { row: FlowRow }) {
  if (row.dst) return <span className="mono strong">{short(row.dst)}</span>;
  return <span className="mono">「{row.raw}」</span>;
}

type Props = {
  mapId: string;
  entry?: string;
  zoom: Zoom;
  onZoom: (z: Zoom) => void;
  onPick: (entry: string) => void;
  onSource?: (file: string, line: number) => void; // ガイドでは、押すと横にソースを出す
  bare?: boolean; // ガイドの中に置くときは見出しを出さない
};

export function FlowView(props: Props) {
  if (!props.entry) {
    return (
      <EntryPicker mapId={props.mapId} title="処理フローの追跡" what="流れ" onPick={props.onPick}>
        <p className="muted">
          入口（URL やコマンドなど、外から呼ばれる関数）を 1 つ選ぶと、そこから呼ばれる関数を、呼ばれる順に木で出します。
          はじめは「段 1」で層をまたぐところだけを見て、全体の筋をつかみます。分かってきたら「段 2」で関数を全部見ます。
        </p>
      </EntryPicker>
    );
  }
  return <FlowBody {...props} entry={props.entry} />;
}

function FlowBody({ mapId, entry, zoom, onZoom, onSource, bare }: Props & { entry: string }) {
  const [external, setExternal] = useState(false);
  const s = useAsync(() => api.flow(mapId, entry, { zoom, external }), [mapId, entry, zoom, external]);
  return (
    <>
      <div className="flow-head">
        {!bare && (
          <div>
            <span className="small muted">入口</span>
            <h1 className="mono">{entry}</h1>
          </div>
        )}
        <div className="segmented" role="group" aria-label="段">
          {ZOOMS.map((z) => (
            <button key={z.z} aria-pressed={zoom === z.z} disabled={!z.ready} title={z.note} onClick={() => onZoom(z.z)}>
              {z.label}
            </button>
          ))}
        </div>
      </div>
      <p className="small muted">{ZOOMS.find((z) => z.z === zoom)?.note}</p>
      <Status s={s}>{(flow) => <FlowTree flow={flow} external={external} setExternal={setExternal} onSource={onSource} />}</Status>
    </>
  );
}

type TreeProps = { flow: Flow; external: boolean; setExternal: (b: boolean) => void; onSource?: (file: string, line: number) => void };

function FlowTree({ flow, external, setExternal, onSource }: TreeProps) {
  const lines = useMemo(() => buildFlowTree(flow.entry.id, flow.rows), [flow]);
  const ctx = useContext(OpenCode);
  const open = onSource ?? ctx;
  const folded = flow.collapsed.external ?? 0;
  const name = (id: string) => flow.nodes[id]?.name ?? short(id);
  return (
    <>
      <div className="chips">
        <Loc file={flow.entry.file} line={flow.entry.line} onOpen={onSource} />
        <span className="pill">つながり {lines.length}</span>
        {flow.zoom === 1 && flow.hidden > 0 && <span className="pill">段 1 で隠した {flow.hidden}</span>}
        {(folded > 0 || external) && flow.zoom === 2 && (
          <button className="chip" aria-pressed={external} onClick={() => setExternal(!external)}>
            {external ? "外の呼び出しを畳む" : `外の呼び出し ${folded} を開く`}
          </button>
        )}
      </div>
      <p className="small muted">
        上から、呼ばれる順に並べています。字下げは「その上の関数の中で呼ぶ」ことを表します。番号は、同じ関数の中で何番目に呼ぶかです。
        名前を押すとその関数の定義を、「〜行目で呼ぶ」を押すと呼んでいる場所を開きます。
      </p>
      <div className="flow ctree">
        <div className="ctree-root">
          <span className="call-no root">入口</span>
          <button className="linklike mono strong" onClick={() => open?.(flow.entry.file, flow.entry.line)}>
            {flow.entry.name}
          </button>
        </div>
        {lines.map((l, i) => {
          const caller = l.row.via ?? l.row.src;
          const src = flow.nodes[caller];
          const dst = l.row.dst ? flow.nodes[l.row.dst] : undefined;
          return (
            <div key={i} className={`flow-row ctree-row ${l.row.status}`} style={{ marginLeft: 12 + l.indent * 28 }}>
              <span className="call-no">{l.no}</span>
              <span className={`kind ${l.row.kind}`}>{KIND[l.row.kind] ?? l.row.kind}</span>
              {dst && open ? (
                <button className="linklike mono strong" onClick={() => open(dst.file, dst.line)}>
                  {short(l.row.dst!)}
                </button>
              ) : (
                <Target row={l.row} />
              )}
              {l.row.status !== "resolved" && (
                <span className={`mark ${l.row.status}`}>
                  {STATUS[l.row.status] ?? l.row.status}
                  {l.row.reason ? ` · ${l.row.reason}` : ""}
                </span>
              )}
              {l.row.origin === "llm" && <span className="pill ai">AI の候補</span>}
              <span className="spacer" />
              {src && (
                <button className="linklike small muted" onClick={() => open?.(src.file, l.row.line)} title={`${src.file}:${l.row.line}`}>
                  ← {name(caller)} の {l.row.line} 行目で呼ぶ
                  {l.row.via ? `（経由 ${short(l.row.via)}）` : ""}
                </button>
              )}
            </div>
          );
        })}
        {lines.length === 0 && <p className="muted small pad">この段で出すつながりはありません。</p>}
      </div>
    </>
  );
}

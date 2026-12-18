import { SequenceDiagram } from "./SequenceDiagram";
import { AiDot } from "../components/AiDot";
import { useContext, useMemo, useState } from "react";
import { api, type FlowRow, type FlowView as Flow } from "../api";
import { EntryPicker } from "../components/EntryPicker";
import { Loc, OpenCode, Title } from "../components/Loc";
import { buildFlowTree } from "../flowTree";
import { reasonLabel, reasonNote } from "../reasons";
import { Term, TermList } from "../components/Term";
import type { TermKey } from "../glossary";
import type { Zoom } from "../route";
import { Status, useAsync } from "../useAsync";

const KIND: Record<string, string> = { calls: "呼ぶ", depends: "依存", references: "使う", decorated_by: "飾り" };
const STATUS: Record<string, string> = { unresolved: "結べない", candidate: "候補", external: "外" };

const ZOOMS: { z: Zoom; label: string; ready: boolean; note: string }[] = [
  { z: 1, label: "レベル 1 サービス", ready: true, note: "層をまたぐ呼び出しだけ。同じ層の中は飛ばして、経由した点を出します" },
  { z: 2, label: "レベル 2 関数", ready: true, note: "流れの中の関数の呼び出しを全部" },
  { z: 3, label: "レベル 3 変数", ready: false, note: "準備中" },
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
  onClear?: () => void; // 入口を変える（一覧に戻る）
  bare?: boolean; // ガイドの中に置くときは見出しを出さない
};

export function FlowView(props: Props) {
  if (!props.entry) {
    return (
      <EntryPicker mapId={props.mapId} title="処理フローの追跡" what="流れ" onPick={props.onPick}>
        <p className="muted">
          入口（URL やコマンドなど、外から呼ばれる関数）を 1 つ選ぶと、そこから呼ばれる関数を、呼ばれる順に木で出します。
          はじめは「レベル 1」で層をまたぐところだけを見て、全体の筋をつかみます。分かってきたら「レベル 2」で関数を全部見ます。
        </p>
      </EntryPicker>
    );
  }
  return <FlowBody {...props} entry={props.entry} />;
}

function FlowBody({ mapId, entry, zoom, onZoom, onSource, onClear, bare }: Props & { entry: string }) {
  const [external, setExternal] = useState(false);
  const [sequence, setSequence] = useState(false);
  const level = sequence ? 2 : zoom;
  const Display = sequence ? SequenceDiagram : FlowTree;
  const s = useAsync(() => api.flow(mapId, entry, { zoom: level, external }), [mapId, entry, level, external]);
  return (
    <div className={bare ? undefined : "read-page"}>
      {!bare && (
        <>
          <div className="read-head">
            <Title entry={entry} />
            {onClear && (
              <button className="secondary small" onClick={onClear}>
                入口を変える
              </button>
            )}
          </div>
          <p className="read-lead">
            {sequence ? "関数ごとの呼び出しを、上から下へ読みます。" : <>この<Term k="entry" />から、何がどの順で<Term k="calls">呼ば</Term>れるかを、木でたどります。</>}
          </p>
          <TermList keys={["entry", "calls", "depends", "references", "decorated_by", "zoom", "unresolved", "candidate", "external"]} />
        </>
      )}
      <div className="flow-head">
        <button className="secondary small" onClick={() => setSequence(!sequence)}>
          {sequence ? "処理フローに戻る" : "シーケンス図"}
        </button>
        {!sequence && (
          <>
            <div className="segmented" role="group" aria-label="レベル">
              {ZOOMS.map((z) => (
                <button key={z.z} aria-pressed={zoom === z.z} disabled={!z.ready} title={z.note} onClick={() => onZoom(z.z)}>
                  {z.label}
                </button>
              ))}
            </div>
            <span className="small muted">{ZOOMS.find((z) => z.z === zoom)?.note}</span>
          </>
        )}
      </div>
      <Status s={s}>
        {(flow) => <Display flow={flow} external={external} setExternal={setExternal} onSource={onSource} />}
      </Status>
    </div>
  );
}

type TreeProps = { flow: Flow; external: boolean; setExternal: (b: boolean) => void; onSource?: (file: string, line: number) => void };

function FlowTree({ flow, external, setExternal, onSource }: TreeProps) {
  const lines = useMemo(() => buildFlowTree(flow.entry.id, flow.rows), [flow]);
  // 中を持つ行と、その中の行の数。はじめは入口の直下だけを見せ、ほかは畳む（Issue #133）
  const kids = useMemo(() => {
    const n = lines.map(() => 0);
    lines.forEach((l, i) => {
      for (let j = i + 1; j < lines.length && lines[j].indent > l.indent; j++) n[i]++;
    });
    return n;
  }, [lines]);
  // すぐ下で呼ぶ数（字下げが 1 つ深い行）。畳んだ行の「中で N つ呼ぶ」に使う
  const direct = useMemo(() => {
    const n = lines.map(() => 0);
    lines.forEach((l, i) => {
      for (let j = i + 1; j < lines.length && lines[j].indent > l.indent; j++) if (lines[j].indent === l.indent + 1) n[i]++;
    });
    return n;
  }, [lines]);
  const [openSet, setOpenSet] = useState<Set<number>>(() => new Set());
  const toggle = (i: number) =>
    setOpenSet((o) => {
      const next = new Set(o);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });
  const shown = useMemo(() => {
    const out: number[] = [];
    let hideBelow = Infinity; // この字下げより深い行は隠す
    lines.forEach((l, i) => {
      if (l.indent > hideBelow) return;
      hideBelow = Infinity;
      out.push(i);
      if (kids[i] > 0 && !openSet.has(i)) hideBelow = l.indent;
    });
    return out;
  }, [lines, kids, openSet]);
  const ctx = useContext(OpenCode);
  const open = onSource ?? ctx;
  const folded = flow.collapsed.external ?? 0;
  const name = (id: string) => flow.nodes[id]?.name ?? short(id);
  return (
    <>
      <div className="chips">
        <Loc file={flow.entry.file} line={flow.entry.line} onOpen={onSource} />
        <span className="pill">つながり {lines.length}</span>
        <span className="tree-tools">
          <button className="chip" onClick={() => setOpenSet(new Set(kids.flatMap((k, i) => (k > 0 ? [i] : []))))}>
            すべて開く
          </button>
          <button className="chip" onClick={() => setOpenSet(new Set())}>
            すべて畳む
          </button>
        </span>
        {flow.zoom === 1 && flow.hidden > 0 && <span className="pill">レベル 1 で隠した {flow.hidden}</span>}
        {(folded > 0 || external) && flow.zoom === 2 && (
          <button className="chip" aria-pressed={external} onClick={() => setExternal(!external)}>
            {external ? "外の呼び出しを畳む" : `外の呼び出し ${folded} を開く`}
          </button>
        )}
      </div>
      <p className="small muted">
        上から、呼ばれる順に並べています。字下げは「その上の関数の中で呼ぶ」ことを表します。番号は、同じ関数の中で何番目に呼ぶかです。
        はじめは入口が直接呼ぶものだけを出しています。「▸」か「中で〜つ呼ぶ」を押すと、その関数の中で呼ぶものが開きます。名前を押すとその関数の定義を、右の「〜行目」を押すと呼んでいる場所を開きます。
      </p>
      <div className="flow ctree">
        <div className="ctree-root">
          <span className="call-no root">入口</span>
          <button className="linklike mono strong" onClick={() => open?.(flow.entry.file, flow.entry.line)}>
            {flow.entry.name}
          </button>
        </div>
        {shown.map((i) => {
          const l = lines[i];
          const caller = l.row.via ?? l.row.src;
          const src = flow.nodes[caller];
          const dst = l.row.dst ? flow.nodes[l.row.dst] : undefined;
          return (
            <div key={i} className={`flow-row ctree-row ${l.row.status}`} style={{ marginLeft: 12 + l.indent * 28 }}>
              {kids[i] > 0 ? (
                <button
                  className="twist"
                  aria-expanded={openSet.has(i)}
                  aria-label={`${l.row.dst ? short(l.row.dst) : l.row.raw} の中を${openSet.has(i) ? "畳む" : "開く"}`}
                  onClick={() => toggle(i)}
                >
                  {openSet.has(i) ? "▾" : "▸"}
                </button>
              ) : (
                <span className="twist-pad" />
              )}
              <span className="call-no">{l.no}</span>
              {l.row.kind in KIND ? (
                <Term k={l.row.kind as TermKey} className={`kind ${l.row.kind}`}>
                  {KIND[l.row.kind]}
                </Term>
              ) : (
                <span className={`kind ${l.row.kind}`}>{l.row.kind}</span>
              )}
              {dst && open ? (
                <button className="linklike mono strong" onClick={() => open(dst.file, dst.line)}>
                  {short(l.row.dst!)}
                </button>
              ) : (
                <Target row={l.row} />
              )}
              {l.row.status !== "resolved" && (
                <span className={`mark ${l.row.status}`}>
                  {l.row.status in STATUS ? <Term k={l.row.status as TermKey}>{STATUS[l.row.status]}</Term> : l.row.status}
                  {l.row.reason ? (
                    <>
                      {" · "}
                      <span className="why" title={reasonNote(l.row.reason)}>
                        {reasonLabel(l.row.reason)}
                      </span>
                    </>
                  ) : (
                    ""
                  )}
                </span>
              )}
              {kids[i] > 0 && !openSet.has(i) && (
                <button className="linklike small ctree-inner" onClick={() => toggle(i)}>
                  中で {direct[i]} つ呼ぶ
                </button>
              )}
              {l.row.origin === "llm" && <AiDot />}
              {src && (
                <button
                  className="linklike small muted nowrap"
                  onClick={() => open?.(src.file, l.row.line)}
                  title={`${name(caller)} の ${l.row.line} 行目で呼ぶ（${src.file}:${l.row.line}）`}
                  aria-label={`${name(caller)} の ${l.row.line} 行目で呼ぶ`}
                >
                  {l.row.line} 行目
                  {l.row.via ? `（経由 ${short(l.row.via)}）` : ""}
                </button>
              )}
            </div>
          );
        })}
        {lines.length === 0 && <p className="muted small pad">このレベルで出すつながりはありません。</p>}
      </div>
    </>
  );
}

import { useContext, useMemo, useState } from "react";
import type { FlowRow, FlowView } from "../api";
import { AiDot } from "../components/AiDot";
import { OpenCode } from "../components/Loc";
import { reasonLabel } from "../reasons";
import "./sequence.css";

type Step = { row: FlowRow; stop?: string };
type Page = { lanes: string[]; steps: Step[]; offset: number };

// 同じ関数は一度だけ展開する。深い地図でも JS のコールスタックに依存しない。
function sequencePages(flow: FlowView): Page[] {
  const calls = new Map<string, FlowRow[]>();
  for (const row of flow.rows) {
    if (row.kind !== "calls") continue;
    const list = calls.get(row.src) ?? [];
    list.push(row);
    calls.set(row.src, list);
  }
  for (const list of calls.values()) list.sort((a, b) => a.line - b.line);

  const pages: Page[] = [];
  const path = new Set([flow.entry.id]);
  const seen = new Set(path);
  const stack = [{ id: flow.entry.id, next: 0 }];
  while (stack.length) {
    const frame = stack[stack.length - 1];
    const row = calls.get(frame.id)?.[frame.next++];
    if (!row) {
      path.delete(frame.id);
      stack.pop();
      continue;
    }
    const dst = row.dst;
    let stop: string | undefined;
    if (dst && path.has(dst)) stop = "再帰";
    else if (dst && calls.has(dst)) {
      if (seen.has(dst)) stop = "展開済みのため省略";
      else {
        path.add(dst);
        seen.add(dst);
        stack.push({ id: dst, next: 0 });
      }
    }

    // 空文字は静的に結べなかった呼び先をまとめる列。
    const pair = [row.src, dst ?? ""];
    let page = pages.at(-1);
    if (!page || page.steps.length >= 20 || new Set([...page.lanes, ...pair]).size > 6) {
      page = { lanes: [], steps: [], offset: page ? page.offset + page.steps.length : 0 };
      pages.push(page);
    }
    for (const id of pair) if (!page.lanes.includes(id)) page.lanes.push(id);
    page.steps.push({ row, stop });
  }
  return pages;
}

type Props = {
  flow: FlowView;
  external: boolean;
  setExternal: (show: boolean) => void;
  onSource?: (file: string, line: number) => void;
};

export function SequenceDiagram({ flow, external, setExternal, onSource }: Props) {
  const context = useContext(OpenCode);
  const open = onSource ?? context;
  const pages = useMemo(() => sequencePages(flow), [flow]);
  const [index, setIndex] = useState(0);
  const page = pages[index];
  const folded = flow.collapsed.external ?? 0;
  const node = (id: string) => id === flow.entry.id ? flow.entry : flow.nodes[id];
  const name = (id: string) => {
    const short = id.split(".").slice(-2).join(".");
    return short.length > 30 ? short.slice(0, 12) + "…" + short.slice(-12) : short;
  };
  return (
    <section className="sequence" aria-label="シーケンス図">
      <p className="small">
        <strong>ソース順の推定</strong>（レベル 2・静的解析）。実行記録ではありません。
        同じ行の順序や実際の分岐は確定できません。列名で定義、行番号で呼び出し元を開きます。
      </p>
      <div className="chips">
        {(folded > 0 || external) && (
          <button className="chip" onClick={() => setExternal(!external)}>
            {external ? "外の呼び出しを畳む" : `外の呼び出し ${folded} 件を省略中（開く）`}
          </button>
        )}
        {pages.length > 1 && <>
          <button className="chip" disabled={!index} onClick={() => setIndex(index - 1)}>前へ</button>
          <span className="small" aria-live="polite">{index + 1} / {pages.length} ページ</span>
          <button className="chip" disabled={index + 1 === pages.length} onClick={() => setIndex(index + 1)}>次へ</button>
        </>}
      </div>
      {!page ? <p>表示できる呼び出しはありません。</p> : (
        <div key={index}>
          <details className="seq-names small">
            <summary>列の正式名を左から順に見る</summary>
            {page.lanes.map(id => <div key={id} className="mono">{id || "呼び先不明"}</div>)}
          </details>
          <div className="seq-scroll" tabIndex={0} role="region" aria-label="呼び出しの順序">
            <div style={{ minWidth: page.lanes.length * 124 }}>
              <div className="seq-head">
                {page.lanes.map((id) => {
                  const target = node(id);
                  const label = name(id);
                  const dot = label.indexOf(".");
                  const text = dot < 0 ? label : <>{label.slice(0, dot + 1)}<wbr />{label.slice(dot + 1)}</>;
                  return <div key={id} title={id}>
                    {id === flow.entry.id && <div className="small muted">入口</div>}
                    {target && open
                      ? <button className="mono linklike" onClick={() => open(target.file, target.line)}>{text}</button>
                      : <span className="mono">{id ? text : "呼び先不明"}</span>}
                  </div>;
                })}
              </div>
              <ol start={page.offset + 1}>
                {page.steps.map(({ row, stop }, i) => {
                  const from = page.lanes.indexOf(row.src);
                  const to = page.lanes.indexOf(row.dst ?? "");
                  const unit = 100 / page.lanes.length;
                  const src = node(row.src);
                  return (
                    <li key={i}>
                      <div className="seq-track" aria-hidden="true">
                        {page.lanes.map(id => <span key={id} />)}
                        <b className={from === to ? "loop" : from > to ? "left" : "right"}
                          style={{ left: `${(Math.min(from, to) + 0.5) * unit}%`, width: from === to ? 28 : `${Math.abs(to - from) * unit}%` }} />
                      </div>
                      <div className="seq-caption">
                        <strong>{page.offset + i + 1}</strong>
                        {row.status === "candidate" && <span className="pill">分岐候補</span>}
                        {row.status === "unresolved" && <span className="pill">未解決</span>}
                        {row.status === "external" && <span className="pill">外部</span>}
                        {stop && <span className="pill">{stop}</span>}
                        {row.origin === "llm" && <AiDot />}
                        <span className="mono">{name(row.src)} → {row.dst ? name(row.dst) : row.raw ?? "?"}</span>
                        {row.reason && <span className="muted">{reasonLabel(row.reason)}</span>}
                        {src && open && <button className="linklike" title={src.file} onClick={() => open(src.file, row.line)}>{row.line} 行目</button>}
                      </div>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

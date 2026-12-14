// アーキテクチャと責務（FR-WB, ADR 0043）。層を上から下へ縦に並べ、モジュール名とファイルの場所を省かずに出す。
// 層どうしの依存は矢印の図にする。ふつうの向き（上から下）は細く、飛び越しと逆向きは赤く太くする。
import { useContext, useState } from "react";
import { api, type LayerGraph } from "../api";
import { Loc, OpenCode } from "../components/Loc";
import { Status, useAsync } from "../useAsync";
import { Splitter, usePaneWidth } from "../components/Splitter";

type Edge = LayerGraph["edges"][number];

export const DIRECTION: Record<Edge["direction"], { label: string; text: string }> = {
  down: { label: "ふつうの向き", text: "上の層から下の層へつながっています。層の決まりどおりの向きです。" },
  skip: {
    label: "飛び越し",
    text: "層を飛び越して、間の層を通らずに下へつながっています。間の層がするはずの仕事（チェックや変換）が抜けていないか、ここを読んで確かめます。",
  },
  reverse: {
    label: "逆向き",
    text: "下の層が上の層を呼んでいます。向きが逆で、層の決まりを破っています。どの関数がなぜ上を呼ぶのかを読むと、設計のゆがみが見つかります。",
  },
  side: { label: "横どうし", text: "同じ高さの層どうしのつながりです。" },
  free: { label: "決まりの外", text: "層を決められなかったモジュール（未分類など）とのつながりです。" },
};

const BAD = new Set<Edge["direction"]>(["skip", "reverse"]);
const BOX_X = 150;
const BOX_W = 220;
const BOX_H = 44;
const GAP = 34;

function key(e: Edge) {
  return `${e.src}>${e.dst}`;
}

export function ArchView({ mapId }: { mapId: string }) {
  const s = useAsync(
    () => Promise.all([api.layers(mapId), api.layerGraph(mapId), api.files(mapId)]),
    [mapId],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [showFree, setShowFree] = useState(false);
  const [graphW, setGraphW] = usePaneWidth("arch-graph", 520, 300, 1000);
  const open = useContext(OpenCode);
  return (
    <Status s={s}>
      {([v, g, f]) => {
        const fileOf = new Map(f.items.map((x) => [x.module, x.path]));
        const title = new Map(g.layers.map((l) => [l.id, l.title]));
        // 層を決められなかったもの（未分類・移行など）は、既定では図に描かない（線が多すぎて向きが読めなくなる）。
        const order = [...g.layers].filter((l) => showFree || l.rank !== null).sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
        const hiddenFree = g.edges.filter((e) => e.direction === "free").length;
        const y = new Map(order.map((l, i) => [l.id, 16 + i * (BOX_H + GAP)]));
        const height = 32 + order.length * (BOX_H + GAP) - GAP;
        const rankOrder = (e: Edge) => (BAD.has(e.direction) ? 0 : e.direction === "free" ? 2 : 1);
        const edges = g.edges
          .filter((e) => y.has(e.src) && y.has(e.dst) && (showFree || e.direction !== "free"))
          .sort((a, b) => rankOrder(a) - rankOrder(b) || b.count - a.count);
        const bad = edges.filter((e) => BAD.has(e.direction));
        const sel = edges.find((e) => key(e) === picked) ?? null;
        let right = 0;
        let left = 0;
        const arcs = edges.map((e) => {
          const ys = (y.get(e.src) ?? 0) + BOX_H / 2;
          const yd = (y.get(e.dst) ?? 0) + BOX_H / 2;
          const up = yd < ys;
          // 下へ向かう矢印は右側、上へ戻る（逆向き）矢印は左側に描く。
          const n = up ? left++ : right++;
          const x0 = up ? BOX_X : BOX_X + BOX_W;
          const bend = up ? -(30 + n * 22) : 30 + n * 22;
          const d = `M ${x0} ${ys - 6} C ${x0 + bend} ${ys - 6}, ${x0 + bend} ${yd + 6}, ${x0 + (up ? -4 : 4)} ${yd + 6}`;
          return { e, d, lx: x0 + bend * 0.78, ly: (ys + yd) / 2 };
        });
        return (
          <>
            <div className="view-head">
              <h1>アーキテクチャと責務</h1>
              <p className="muted">
                モジュールを、入口と名前の決まりで層に分けました（プログラム）。上の層が下の層を使うのがふつうの向きです。図の赤い矢印は、層を飛び越すつながりか、逆向きのつながりです（{bad.length} 本）。矢印を押すと、そのつながりを作っている呼び出しの例と、コードの場所が出ます。
              </p>
            </div>
            <div className="arch" style={{ gridTemplateColumns: `min(${graphW}px, 70%) 6px minmax(0, 1fr)` }}>
              <section className="arch-graph">
                <h2>層の依存</h2>
                <svg role="img" aria-label="層の依存の図" viewBox={`0 0 520 ${height}`} className="layer-svg">
                  <defs>
                    <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                      <path d="M0,0 L10,5 L0,10 z" className="arr-ok" />
                    </marker>
                    <marker id="arr-bad" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                      <path d="M0,0 L10,5 L0,10 z" className="arr-bad" />
                    </marker>
                  </defs>
                  {order.map((l) => (
                    <g key={l.id} className="layer-box">
                      <rect x={BOX_X} y={y.get(l.id)} width={BOX_W} height={BOX_H} rx={8} />
                      <text x={BOX_X + BOX_W / 2} y={(y.get(l.id) ?? 0) + 20} textAnchor="middle" className="lb-title">
                        {l.title}
                      </text>
                      <text x={BOX_X + BOX_W / 2} y={(y.get(l.id) ?? 0) + 36} textAnchor="middle" className="lb-sub">
                        {l.modules} モジュール
                      </text>
                    </g>
                  ))}
                  {arcs.map(({ e, d, lx, ly }) => {
                    const isBad = BAD.has(e.direction);
                    const on = picked === key(e);
                    return (
                      <g key={key(e)} className="dep-g" onClick={() => setPicked(on ? null : key(e))}>
                        <path d={d} className={`dep ${e.direction}${isBad ? " bad" : ""}${on ? " on" : ""}`} markerEnd={`url(#${isBad ? "arr-bad" : "arr"})`} />
                        <path d={d} className="dep-hit" />
                        <text x={lx} y={ly} textAnchor="middle" className={`dep-n${isBad ? " bad" : ""}`}>
                          {e.count}
                        </text>
                      </g>
                    );
                  })}
                </svg>
                <p className="small muted">右側の矢印は下へ向かうつながり、左側の矢印は上へ戻るつながりです。数字は呼び出しなどの本数です。</p>
                {hiddenFree > 0 && (
                  <label className="small">
                    <input type="checkbox" checked={showFree} onChange={(e) => setShowFree(e.target.checked)} /> 層を決められなかったモジュールとのつながり（{hiddenFree} 本）も描く
                  </label>
                )}
              </section>
              <Splitter label="依存の図の幅" value={graphW} min={300} max={1000} onChange={setGraphW} />
              <section className="arch-edges">
                <h2>つながりの一覧</h2>
                {!sel && <p className="small muted">赤いものから順に並べています。押すと、例とコードの場所が出ます。</p>}
                {sel && (
                  <div className="dep-detail">
                    <h3>
                      {title.get(sel.src)} → {title.get(sel.dst)}（{DIRECTION[sel.direction].label}）
                    </h3>
                    <p className="small">{DIRECTION[sel.direction].text}</p>
                    {sel.examples.length > 0 ? (
                      <table className="small">
                        <thead>
                          <tr>
                            <th>使う側</th>
                            <th>使われる側</th>
                            <th>場所</th>
                          </tr>
                        </thead>
                        <tbody>
                          {sel.examples.map((x) => (
                            <tr key={`${x.src}-${x.dst}-${x.line}`}>
                              <td className="mono">{x.src}</td>
                              <td className="mono">{x.dst}</td>
                              <td>
                                <Loc file={x.file} line={x.line} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    ) : (
                      <p className="small muted">例はありません。</p>
                    )}
                    {sel.count > sel.examples.length && <p className="small muted">例は {sel.examples.length} 件だけ出しています（全部で {sel.count} 本）。</p>}
                  </div>
                )}
                <ul className="plain dep-list">
                  {edges.map((e) => (
                    <li key={key(e)}>
                      <button
                        className={`dep-row${BAD.has(e.direction) ? " bad" : ""}${picked === key(e) ? " on" : ""}`}
                        onClick={() => setPicked(picked === key(e) ? null : key(e))}
                      >
                        <span>
                          {title.get(e.src)} → {title.get(e.dst)}
                        </span>
                        <span className="small">
                          {DIRECTION[e.direction].label}・{e.count} 本
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
            <h2>層とモジュール</h2>
            <ol className="layer-list" aria-label="層とモジュール">
              {v.layers
                .filter((ly) => ly.modules.length > 0)
                .map((ly) => (
                  <li key={ly.id} className="layer-item">
                    <div className="layer-head">
                      <h3>{ly.title}</h3>
                      <span className="small muted">{ly.modules.length} モジュール</span>
                      {ly.id !== "unclassified" && (
                        <span className={`pill ${ly.by === "llm" ? "ai" : "prog"}`}>{ly.by === "llm" ? "AI が分けた" : "決まりで分けた"}</span>
                      )}
                    </div>
                    <p className="small">{ly.role}</p>
                    <ul className="plain mod-rows">
                      {ly.modules.map((m) => {
                        const file = fileOf.get(m);
                        return (
                          <li key={m}>
                            <span className="mono">{m}</span>
                            {file &&
                              (open ? (
                                <button className="mod-file mono small" title="押すとコードを開く" onClick={() => open(file, 1)}>
                                  {file}
                                </button>
                              ) : (
                                <span className="mod-file mono small">{file}</span>
                              ))}
                          </li>
                        );
                      })}
                    </ul>
                  </li>
                ))}
            </ol>
          </>
        );
      }}
    </Status>
  );
}

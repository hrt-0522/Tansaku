import { useState } from "react";
import { api, type ExternalUse, type IoView as Io } from "../api";
import { EntryPicker } from "../components/EntryPicker";
import { Loc } from "../components/Loc";
import { Status, useAsync } from "../useAsync";

// 層の名前（サーバーの architecture.LAYERS と同じ）
const LAYER: Record<string, string> = {
  api: "API（受け口）",
  deps: "依存の注入",
  service: "処理",
  model: "モデル",
  infra: "基盤",
  migration: "DB の移行",
  test: "テスト",
  unclassified: "まだ分けていない",
};
const NAMES = 4;

type Props = { mapId: string; entry?: string; onPick: (entry: string) => void; onFlow: (entry: string) => void };

export function IoView(props: Props) {
  if (!props.entry)
    return (
      <EntryPicker mapId={props.mapId} title="入出力と依存関係" what="機能" onPick={props.onPick}>
        <p className="muted">
          入口を 1 つ選ぶと、その機能が受け取るもの（引数・依存）、通るモジュール（層ごと）、頼る外のライブラリを出します。
          流れを読んだあとに見ると、その機能の境目がわかります。
        </p>
      </EntryPicker>
    );
  return <IoBody {...props} entry={props.entry} />;
}

function IoBody({ mapId, entry, onFlow }: Props & { entry: string }) {
  const s = useAsync(() => api.io(mapId, entry), [mapId, entry]);
  return (
    <>
      <div className="flow-head">
        <div>
          <span className="small muted">入口</span>
          <h1 className="mono">{entry}</h1>
        </div>
        <button className="secondary" onClick={() => onFlow(entry)}>
          流れを見る
        </button>
      </div>
      <p className="small muted">地図から数えました（プログラム）。返すもの・投げる例外は、まだ地図にありません。</p>
      <Status s={s}>{(io) => <IoBodyView io={io} />}</Status>
    </>
  );
}

function IoBodyView({ io }: { io: Io }) {
  return (
    <div className="io-grid">
      <section className="card">
        <div className="card-title">
          <h2>受け取るもの</h2>
          <span className="small muted">{io.receives.length}</span>
        </div>
        {io.receives.length === 0 && <p className="small muted">本文の形も依存の注入もありません。</p>}
        <ul className="plain">
          {io.receives.map((r, i) => (
            <li key={i} style={{ paddingLeft: `${(r.depth - 1) * 16}px` }}>
              <span className="pill">{r.kind === "body" ? "本文の形" : "依存の注入"}</span>{" "}
              <span className="mono">{r.raw}</span>
              {r.status === "unresolved" && <span className="pill warn">結べない</span>}
              {r.node && (
                <>
                  {" "}
                  <Loc file={r.node.file} line={r.node.line} />
                </>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section className="card">
        <div className="card-title">
          <h2>頼る中のモジュール</h2>
          <span className="small muted">{io.modules.length}</span>
        </div>
        <table>
          <thead>
            <tr>
              <th>モジュール</th>
              <th>層</th>
              <th>届く点</th>
            </tr>
          </thead>
          <tbody>
            {io.modules.map((m) => (
              <tr key={m.module}>
                <td className="mono">{m.module}</td>
                <td className="small nowrap">{LAYER[m.layer] ?? m.layer}</td>
                <td className="small">{m.functions}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="card">
        <div className="card-title">
          <h2>外のライブラリ</h2>
          <span className="small muted">{io.externals.length}</span>
        </div>
        {io.externals.map((x) => (
          <External key={x.package} x={x} />
        ))}
        {io.unresolved > 0 && <p className="small muted">結べないつながり {io.unresolved} 本（流れの画面で見られます）</p>}
      </section>
    </div>
  );
}

function External({ x }: { x: ExternalUse }) {
  const [all, setAll] = useState(false);
  const short = (n: string) => (n.startsWith(x.package + ".") ? n.slice(x.package.length + 1) : n);
  const names = all ? x.names : x.names.slice(0, NAMES);
  return (
    <div className="ext">
      <div>
        <strong className="mono">{x.package}</strong> <span className="small muted">呼び出し {x.calls}</span>
      </div>
      <div className="chips">
        {names.map((n) => (
          <span key={n} className="chip mono small">
            {short(n)}
          </span>
        ))}
        {!all && x.names.length > NAMES && (
          <button className="chip" onClick={() => setAll(true)}>
            あと {x.names.length - NAMES}
          </button>
        )}
      </div>
    </div>
  );
}

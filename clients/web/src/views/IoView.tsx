import { useState } from "react";
import { api, type ExternalUse, type IoView as Io } from "../api";
import { EntryPicker } from "../components/EntryPicker";
import { Loc, Title } from "../components/Loc";
import { Term, TermList } from "../components/Term";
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
const ORDER = ["api", "deps", "service", "model", "infra", "migration", "test", "unclassified"];

type Props = {
  mapId: string;
  entry?: string;
  onPick: (entry: string) => void;
  onFlow: (entry: string) => void;
  onClear?: () => void; // 入口を変える（一覧に戻る）
};

export function IoView(props: Props) {
  if (!props.entry)
    return (
      <EntryPicker mapId={props.mapId} title="入出力と依存関係" what="機能" onPick={props.onPick}>
        <p className="muted">
          入口を 1 つ選ぶと、その機能が受け取るもの（引数・依存）、通るモジュール（層ごと）、頼る外のライブラリ、戻り値の型注釈や例外の記述を出します。
          流れを読んだあとに見ると、その機能の境目がわかります。
        </p>
      </EntryPicker>
    );
  return <IoBody {...props} entry={props.entry} />;
}

function IoBody({ mapId, entry, onFlow, onClear }: Props & { entry: string }) {
  const s = useAsync(() => api.io(mapId, entry), [mapId, entry]);
  return (
    <div className="read-page">
      <div className="read-head">
        <Title entry={entry} />
        <button className="secondary small" onClick={() => onFlow(entry)}>
          流れを見る
        </button>
        {onClear && (
          <button className="secondary small" onClick={onClear}>
            入口を変える
          </button>
        )}
      </div>
      <p className="read-lead">この機能に何が入ってきて、どこを通り、何に頼るか（機能の境目）を、上から順に見ます。</p>
      <TermList keys={["entry", "body", "inject", "module", "layer", "reach", "external", "unresolved"]} />
      <Status s={s}>{(io) => <IoBodyView io={io} />}</Status>
    </div>
  );
}

// ① 受け取るもの → ② 通るモジュール（層の順）→ ③ 外のライブラリ の順に、1 本の流れで出す（Issue #133）
function IoBodyView({ io }: { io: Io }) {
  const outputs = io.outputs ?? [];
  const byLayer = ORDER.map((ly) => ({ ly, mods: io.modules.filter((m) => m.layer === ly) }))
    .concat([{ ly: "other", mods: io.modules.filter((m) => !ORDER.includes(m.layer)) }])
    .filter((g) => g.mods.length > 0);
  return (
    <>
      <section className="read-sec">
        <h2>
          ① 受け取るもの <span className="small muted">{io.receives.length}</span>
        </h2>
        <p className="small muted">入口の関数が受け取る本文の形と、フレームワークが渡す依存（Depends など）です。</p>
        {io.receives.length === 0 && <p className="small muted">本文の形も依存の注入もありません。</p>}
        <ul className="read-rows">
          {io.receives.map((r, i) => (
            <li key={i} style={{ paddingLeft: `${4 + (r.depth - 1) * 20}px` }}>
              <span className="pill">{r.kind === "body" ? <Term k="body" /> : <Term k="inject" />}</span>
              <span className="mono grow">{r.raw}</span>
              {r.status === "unresolved" && <span className="pill warn">結べない</span>}
              {r.node && <Loc file={r.node.file} line={r.node.line} />}
            </li>
          ))}
        </ul>
      </section>
      <section className="read-sec">
        <h2>
          ② 通るモジュール <span className="small muted">{io.modules.length}</span>
        </h2>
        <p className="small muted">この入口から届く関数が入っているモジュールを、層の順（受け口 → 処理 → モデル → 基盤）に並べました。数は、そのモジュールの中で、この入口から届く関数の数です。</p>
        {byLayer.map((g) => (
          <div key={g.ly}>
            <h3>
              {LAYER[g.ly] ?? "そのほか"} <span className="small muted">{g.mods.length}</span>
            </h3>
            <ul className="read-rows">
              {g.mods.map((m) => (
                <li key={m.module}>
                  <span className="mono grow">{m.module}</span>
                  <span className="small muted nowrap">
                    <Term k="reach">届く</Term>関数 {m.functions}
                  </span>
                  {m.file && <Loc file={m.file} line={1} />}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
      <section className="read-sec">
        <h2>
          ③ 頼る外のライブラリ <span className="small muted">{io.externals.length}</span>
        </h2>
        <p className="small muted">リポジトリの外のもの（標準ライブラリを含む）を、呼ぶ数の多い順に並べました。</p>
        {io.externals.map((x) => (
          <External key={x.package} x={x} />
        ))}
        {io.unresolved > 0 && <p className="small muted">結べないつながり {io.unresolved} 本（流れの画面で見られます）</p>}
      </section>
      <section className="read-sec">
        <h2>④ 返すものと例外 <span className="small muted">{outputs.length}</span></h2>
        <p className="small muted">
          入口自身の型宣言と raise の記述です。実際に返る値の型や、例外が呼び出し元まで届くかは分かりません。
        </p>
        {outputs.length === 0 && <p className="small muted">この入口には表示できる記録がありません。</p>}
        <ul className="read-rows">
          {outputs.map((o, i) => (
            <li key={i}>
              <span className="pill">{OUTPUT_LABEL[o.kind]}</span>
              <div className="mono grow">
                {o.kind === "response_model" && o.methods?.length && o.path ? (
                  <div className="small muted">{o.methods.join(", ")} {o.path}</div>
                ) : null}
                <span>{o.raw}</span>
              </div>
              <Loc file={io.entry.file} line={o.line} />
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

const OUTPUT_LABEL = { returns: "戻り値の型注釈", response_model: "response_model", raises: "raise" };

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

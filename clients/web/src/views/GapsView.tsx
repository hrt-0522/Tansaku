// 地図の穴（Issue #105）：届かない関数と、結べない呼び出し。上の帯の数から開く。
// どちらも「地図が決めきれなかったところ」。理由と場所を出し、場所を押すとコードを開く。
import { useState } from "react";
import { api } from "../api";
import { More } from "../components/More";
import { Status, useAsync } from "../useAsync";

const LIMIT = 100;

// 届かない手がかり（地図が付ける名前）→ 説明。知らない名前はそのまま出す
const HINT: Record<string, string> = {
  external_decorator: "外のライブラリのデコレーターが付いています。そのライブラリから呼ばれる見込みです（イベントの受け口・フックなど）",
  no_inbound: "このリポジトリの中に、この関数を呼ぶところがありません。使われていないか、名前を組み立てて呼ばれている（getattr など）かもしれません",
  only_from_unreached: "呼ぶところはありますが、その呼ぶ元も入口から届きません。呼ぶ元をたどって確かめます",
};

// 手がかりの短い見出し
const HINT_TITLE: Record<string, string> = {
  external_decorator: "外のライブラリから呼ばれる見込み",
  no_inbound: "呼ぶところが無い",
  only_from_unreached: "呼ぶ元も届かない",
};

// 手がかりごとにまとめる（出てきた順）。
function groups<T extends { hint: string }>(items: T[]): [string, T[]][] {
  const m = new Map<string, T[]>();
  for (const it of items) m.set(it.hint, [...(m.get(it.hint) ?? []), it]);
  return [...m.entries()];
}

type Props = { mapId: string; tab?: string; onTab: (tab: string) => void; onGo: (file: string, line: number) => void };

export function GapsView({ mapId, tab = "unreached", onTab, onGo }: Props) {
  return (
    <>
      <div className="view-head">
        <h1>たどれないところ</h1>
        <p className="muted">
          呼び出しをたどれなかったところです。壊れているという意味ではありません。動的な呼び出しや、外から呼ばれる関数など、
          コードを動かさずに読むだけでは決まらないものがあります。ここは自分でソースを見て確かめる場所です。
        </p>
      </div>
      <div className="segmented tabs" role="tablist">
        <button role="tab" aria-selected={tab === "unreached"} aria-pressed={tab === "unreached"} onClick={() => onTab("unreached")}>
          届かない関数
        </button>
        <button role="tab" aria-selected={tab === "unresolved"} aria-pressed={tab === "unresolved"} onClick={() => onTab("unresolved")}>
          結べない呼び出し
        </button>
      </div>
      {tab === "unresolved" ? <Unresolved mapId={mapId} onGo={onGo} /> : <Unreached mapId={mapId} onGo={onGo} />}
    </>
  );
}

function Where({ file, line, onGo }: { file: string; line: number; onGo: Props["onGo"] }) {
  return (
    <button className="loc mono" title={`${file}:${line}（押すとコードを開く）`} onClick={() => onGo(file, line)}>
      {file.split("/").slice(-1)[0]}:{line}
    </button>
  );
}

function Unresolved({ mapId, onGo }: { mapId: string; onGo: Props["onGo"] }) {
  const [limit, setLimit] = useState(LIMIT);
  const s = useAsync(() => api.unresolved(mapId, { limit }), [mapId, limit]);
  return (
    <>
      <p className="small muted">
        呼び出しの行き先（どの関数を呼ぶか）を決められなかったものです。多いのは、型が書かれていない引数や属性を通した呼び出しです。
        型の注釈を足すと、たどれるようになることがあります。
      </p>
      <Status s={s}>
        {(p) => (
          <>
            <div className="table-box">
              <table aria-label="結べない呼び出し">
                <thead>
                  <tr>
                    <th>呼び出し</th>
                    <th>どの関数の中か</th>
                    <th>なぜ決まらないか</th>
                    <th>場所</th>
                  </tr>
                </thead>
                <tbody>
                  {p.items.map((u) => (
                    <tr key={`${u.src}:${u.line}:${u.raw}`}>
                      <td className="mono">{u.raw}</td>
                      <td className="mono small wrap">{u.src.split(".").slice(-2).join(".")}</td>
                      <td className="small">{u.explain}</td>
                      <td>
                        <Where file={u.file} line={u.line} onGo={onGo} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <More total={p.total} shown={p.items.length} onMore={() => setLimit(limit + LIMIT)} />
          </>
        )}
      </Status>
    </>
  );
}

function Unreached({ mapId, onGo }: { mapId: string; onGo: Props["onGo"] }) {
  const [limit, setLimit] = useState(LIMIT);
  const s = useAsync(() => api.unreachable(mapId, { limit }), [mapId, limit]);
  return (
    <>
      <p className="small muted">
        どの入口（URL・コマンド・テストなど）からたどっても届かない関数です。使われていない関数のこともありますが、
        外のライブラリから呼ばれるもの（コールバック・フック）や、名前を組み立てて呼ぶものも、ここに出ます。手がかりを見てから判断してください。
      </p>
      <Status s={s}>
        {(p) => (
          <>
            {groups(p.items).map(([hint, rows]) => (
              <section key={hint} className="gap-group">
                <h3>
                  {HINT_TITLE[hint] ?? hint} <span className="muted small">{rows.length}</span>
                </h3>
                <p className="small muted">{HINT[hint] ?? hint}</p>
                <div className="table-box">
                  <table aria-label={`届かない関数：${HINT_TITLE[hint] ?? hint}`}>
                    <thead>
                      <tr>
                        <th>関数</th>
                        <th>場所</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((u) => (
                        <tr key={u.node_id}>
                          <td>
                            <span className="mono">{u.node_id.split(".").slice(-2).join(".")}</span>
                            <span className="mono small muted wrap block">{u.node_id}</span>
                          </td>
                          <td>
                            <Where file={u.file} line={u.line} onGo={onGo} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ))}
            <More total={p.total} shown={p.items.length} onMore={() => setLimit(limit + LIMIT)} />
          </>
        )}
      </Status>
    </>
  );
}

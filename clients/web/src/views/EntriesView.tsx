import { frameworkLabel, kindLabel } from "../entryKinds";
import { useEffect, useState } from "react";
import { api, type Entry, type MapHead } from "../api";
import { Loc } from "../components/Loc";
import { More } from "../components/More";
import { TermList } from "../components/Term";

const LIMIT = 50;

export function EntriesView({ head, onFlow }: { head: MapHead; onFlow: (entry: string) => void }) {
  const frameworks = Object.keys(head.summary.frameworks);
  const [fw, setFw] = useState<string>(frameworks.includes("fastapi") ? "fastapi" : frameworks[0]);
  const [items, setItems] = useState<Entry[]>([]);
  const [total, setTotal] = useState(0);
  const load = async (offset: number) => {
    const page = await api.entries(head.id, { framework: fw, offset, limit: LIMIT });
    setTotal(page.total);
    setItems((prev) => (offset === 0 ? page.items : [...prev, ...page.items]));
  };
  useEffect(() => {
    void load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [head.id, fw]);
  return (
    <>
      <div className="view-head">
        <h1>エントリーポイント</h1>
        <p className="muted">このコードで、外から最初に呼ばれる関数の一覧です。読みたい機能の入口を選ぶと、そこからの流れを追えます。</p>
        <TermList keys={["entry", "reach"]} />
      </div>
      <div className="chips" role="group" aria-label="入口の種類">
        {frameworks.map((f) => (
          <button key={f} className="chip" aria-pressed={f === fw} onClick={() => setFw(f)}>
            {frameworkLabel(f)} <strong>{head.summary.frameworks[f]}</strong>
          </button>
        ))}
      </div>
      <div className="table-box">
        <table>
          <thead>
            <tr>
              <th>種類</th>
              <th>メソッド</th>
              <th>パス</th>
              <th>関数</th>
              <th>場所</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.node_id}>
                <td className="small">{kindLabel(e.kind)}</td>
                <td className={`mono method ${e.method ?? ""}`}>{e.method}</td>
                <td className="mono">{e.path}</td>
                <td>
                  <button className="linklike mono" onClick={() => onFlow(e.node_id)}>
                    {e.node_id.split(".").slice(-1)[0]}
                  </button>
                </td>
                <td>
                  <Loc file={e.file} line={e.line} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <More total={total} shown={items.length} onMore={() => void load(items.length)} />
    </>
  );
}

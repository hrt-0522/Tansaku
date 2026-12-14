import { frameworkGroups, kindLabel } from "../entryKinds";
import { useEffect, useMemo, useState } from "react";
import { api, type Entry, type MapHead } from "../api";
import { Loc } from "../components/Loc";
import { More } from "../components/More";
import { TermList } from "../components/Term";

const LIMIT = 50;

// まとめたつまみの入口を、中の種類の順に続けて読み込む（Issue #174）
async function fetchRange(mapId: string, frameworks: string[], counts: Record<string, number>, offset: number, limit: number) {
  const out: Entry[] = [];
  let base = 0;
  for (const fw of frameworks) {
    const n = counts[fw] ?? 0;
    const want = offset + out.length;
    if (out.length < limit && want < base + n) {
      const page = await api.entries(mapId, { framework: fw, offset: want - base, limit: limit - out.length });
      out.push(...page.items);
    }
    base += n;
  }
  return out;
}

export function EntriesView({ head, onFlow }: { head: MapHead; onFlow: (entry: string) => void }) {
  const counts = head.summary.frameworks;
  const groups = useMemo(() => frameworkGroups(counts), [counts]);
  const [label, setLabel] = useState<string>(groups[0]?.label ?? "");
  const group = groups.find((g) => g.label === label) ?? groups[0];
  const [loaded, setLoaded] = useState<Entry[]>([]);
  // 1 つの関数が 2 つの種類で入口になっていることがある（例：click と [project.scripts]）。同じ関数は 1 行に
  const items = useMemo(() => {
    const seen = new Set<string>();
    return loaded.filter((e) => !seen.has(e.node_id) && !!seen.add(e.node_id));
  }, [loaded]);
  const load = async (offset: number) => {
    if (!group) return;
    const got = await fetchRange(head.id, group.frameworks, counts, offset, LIMIT);
    setLoaded((prev) => (offset === 0 ? got : [...prev, ...got]));
  };
  useEffect(() => {
    void load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [head.id, label]);
  // 一覧に出ている入口に無い列は出さない
  const hasMethod = items.some((e) => e.method);
  const hasPath = items.some((e) => e.path);
  const hasKind = new Set(items.map((e) => kindLabel(e.kind))).size > 1;
  return (
    <>
      <div className="view-head">
        <h1>エントリーポイント</h1>
        <p className="muted">このコードで、外から最初に呼ばれる関数の一覧です。読みたい機能の入口を選ぶと、そこからの流れを追えます。</p>
        <TermList keys={["entry", "reach"]} />
      </div>
      <div className="chips" role="group" aria-label="入口の種類">
        {groups.map((g) => (
          <button key={g.label} className="chip" aria-pressed={g.label === group?.label} onClick={() => setLabel(g.label)}>
            {g.label} <strong>{g.count}</strong>
          </button>
        ))}
      </div>
      <div className="table-box">
        <table>
          <thead>
            <tr>
              {hasKind && <th>種類</th>}
              {hasMethod && <th>メソッド</th>}
              {hasPath && <th>パス</th>}
              <th>関数</th>
              <th>場所</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.node_id}>
                {hasKind && <td className="small">{kindLabel(e.kind)}</td>}
                {hasMethod && <td className={`mono method ${e.method ?? ""}`}>{e.method}</td>}
                {hasPath && <td className="mono">{e.path}</td>}
                <td>
                  <button className="linklike mono" onClick={() => onFlow(e.node_id)}>
                    {e.node_id.split(".").slice(-1)[0]}
                  </button>
                  <div className="mono small muted">{e.node_id.split(".").slice(0, -1).join(".")}</div>
                </td>
                <td>
                  <Loc file={e.file} line={e.line} depth={2} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <More total={group?.count ?? 0} shown={loaded.length} onMore={() => void load(loaded.length)} />
    </>
  );
}

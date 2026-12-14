// 入口がまだ決まっていない画面で、何を見る画面かを言い、おすすめの入口と探す欄を出す
import { useMemo, useState } from "react";
import { api, type Entry } from "../api";
import { useAsync } from "../useAsync";

const LIMIT = 500;
const SHOW = 30;

type Props = { mapId: string; title: string; what: string; children?: React.ReactNode; onPick: (entry: string) => void };

const entryText = (e: Entry) => [e.method, e.path, e.node_id].filter(Boolean).join(" ");

export function EntryPicker({ mapId, title, what, children, onPick }: Props) {
  const rec = useAsync(() => api.roadmap(mapId), [mapId]);
  const all = useAsync(() => api.entries(mapId, { limit: LIMIT }), [mapId]);
  const [q, setQ] = useState("");
  const found = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length || !all.data) return [];
    return all.data.items.filter((e) => words.every((w) => entryText(e).toLowerCase().includes(w)));
  }, [q, all.data]);
  const picks = rec.data?.steps.find((s) => s.id === "entries")?.items ?? [];
  return (
    <div className="entry-picker">
      <div className="view-head">
        <h1>{title}</h1>
        {children}
      </div>
      <section className="card">
        <h2>おすすめの入口</h2>
        <p className="small muted">
          ロードマップが選んだ、少ない数で多くのコードを覆う入口です。小さい{what}から順に並べています。
        </p>
        {rec.loading && <p className="muted small">読み込み中…</p>}
        {!rec.loading && picks.length === 0 && <p className="muted small">おすすめできる入口がありません。下で探してください。</p>}
        <ul className="plain picks">
          {picks.map((it) => {
            const [label] = it.label.split("  ");
            return (
              <li key={it.node_id}>
                <button className="pick" onClick={() => onPick(it.node_id)}>
                  <span>{label}</span>
                  <span className="mono small muted wrap">{it.node_id}</span>
                  <span className="small muted">届く関数 {it.metrics.reach ?? "?"}（入口からたどって行き着く関数の数）</span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      <section className="card">
        <label htmlFor="entry-q">
          <h2>入口を探す</h2>
        </label>
        <input
          id="entry-q"
          aria-label="入口を探す"
          className="search"
          placeholder="名前・パス・メソッドで探す（例：users GET）"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        {all.data && (
          <p className="small muted">
            入口 {all.data.total}
            {all.data.total > all.data.items.length ? `（先頭の ${all.data.items.length} から探します）` : ""}
          </p>
        )}
        <ul className="plain">
          {found.slice(0, SHOW).map((e) => (
            <li key={e.node_id}>
              <button className="pick" onClick={() => onPick(e.node_id)}>
                <span>{[e.framework, e.kind, e.method, e.path].filter(Boolean).join(" ")}</span>
                <span className="mono small muted wrap">{e.node_id}</span>
              </button>
            </li>
          ))}
        </ul>
        {found.length > SHOW && <p className="small muted">ほか {found.length - SHOW} 件。言葉を足して絞ってください。</p>}
        {q && all.data && found.length === 0 && <p className="small muted">見つかりません。</p>}
      </section>
    </div>
  );
}

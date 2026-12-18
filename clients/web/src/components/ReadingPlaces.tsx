import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { LIMIT, locate, parsePlaces, resolve, same, sourceStart, visit, type Place, type Places, type Reading } from "../readingPlaces";
import "./ReadingPlaces.css";

const KEY = "reading.places";
// ファイルを切り替えても、前の保存が終わってから次の読み書きを行う。
const pending = new Map<string, Promise<void>>();

function usePlaces(mapId: string) {
  const [data, setData] = useState<Places>();
  const [error, setError] = useState("");
  const latest = useRef<Places>(undefined);
  useEffect(() => {
    let alive = true;
    async function load() {
      await pending.get(mapId);
      if (!alive) return;
      const progress = await api.progress(mapId);
      const places = parsePlaces(progress.items[KEY]);
      if (alive) {
        latest.current = places;
        setData(places);
      }
    }
    load().catch(() => alive && setError("記録を読み込めません。画面を開き直してください。"));
    return () => { alive = false; };
  }, [mapId]);

  function save(change: (previous: Places) => Partial<Places>) {
    if (!latest.current) return;
    const next = { ...latest.current, ...change(latest.current) };
    if (next.history === latest.current.history && next.bookmarks === latest.current.bookmarks) return;
    latest.current = next;
    setData(next);
    const write = (pending.get(mapId) ?? Promise.resolve())
      .then(() => api.putProgress(mapId, KEY, next))
      .then(() => setError(""), () => setError("記録を保存できません。"))
      .finally(() => {
        if (pending.get(mapId) === write) pending.delete(mapId);
      });
    pending.set(mapId, write);
  }
  return { data, save, error };
}

function label(p: Place) {
  if (!p.scope) return `${p.file} · ${p.offset + 1} 行目`;
  return `${p.scope} · ${p.file} · ${p.offset ? "先頭から " + (p.offset + 1) + " 行目" : "定義"}`;
}

type Props = { mapId: string; reading?: Reading; onResume: (reading: Reading) => void };

export function ReadingPlaces({ mapId, reading, onResume }: Props) {
  const { data, save, error } = usePlaces(mapId);
  const dialog = useRef<HTMLDialogElement>(null);
  const [current, setCurrent] = useState<Place>();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const ready = !!data;
  useEffect(() => {
    setCurrent(undefined);
    setMessage("");
    if (!ready || !reading) return;
    let active = true;
    locate(reading).then(place => {
      if (!active) return;
      if (place) {
        setCurrent(place);
        save(({ history }) => ({ history: visit(history, place) }));
      } else {
        setMessage("この行の範囲を確認できないため、記録できません。");
      }
    }).catch(() => active && setMessage("この場所を記録できません。"));
    return () => { active = false; };
    // 削除操作では再記録しない。
  }, [reading, ready]);

  async function resume(p: Place) {
    setBusy(true);
    setMessage("");
    try {
      const outline = await api.outline(mapId, p.file);
      const first = p.scope ? outline.defs.find(d => d.id === p.scope)?.line : 1;
      if (!first) throw new Error();
      const src = await api.source(mapId, p.file, sourceStart(first + p.offset));
      const line = await resolve(p, src, outline);
      if (!line) throw new Error();
      if (!dialog.current?.open) return;
      dialog.current.close();
      onResume({ src, outline, line });
    } catch {
      setMessage("場所を確認できません。ファイルの変更や削除、接続を確認してください。");
    } finally {
      setBusy(false);
    }
  }

  function toggle(p: Place, name: string) {
    if (!data) return;
    const marked = data.bookmarks.some(b => same(b, p));
    return <button className="secondary small" aria-pressed={marked}
      onClick={() => save(({ bookmarks }) => ({ bookmarks: marked ? bookmarks.filter(b => !same(b, p)) : [p, ...bookmarks] }))}>
      {name}{marked ? "のしおりを解除" : "にしおりを追加"}
    </button>;
  }

  function list(key: keyof Places) {
    const items = data?.[key] ?? [];
    const marks = key === "bookmarks";
    if (!items.length) return <p className="muted">{marks ? "しおり" : "履歴"}はありません。</p>;
    return <ol>{items.map((p, i) => (
      <li key={JSON.stringify(p)}>
        <button className="linklike" disabled={busy} onClick={() => resume(p)}>
          {!marks && !i && <strong>再開 · </strong>}{label(p)}
        </button>
        <button className="secondary small" aria-label={(marks ? "しおりを解除：" : "履歴から削除：") + label(p)}
          onClick={() => save(prev => ({ [key]: prev[key].filter(item => item !== p) }))}>{marks ? "解除" : "削除"}</button>
      </li>
    ))}</ol>;
  }

  const definition = reading?.outline.defs.find(d => d.id === current?.scope);
  return <>
    <button className="secondary small reading-open" aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}>
      しおりと履歴
    </button>
    {error && <p className="error small" role="alert">{error}</p>}
    <dialog className="reading-places" ref={dialog} aria-label="しおりと履歴">
      <header><h2>しおりと履歴</h2><button className="secondary small" onClick={() => dialog.current?.close()}>閉じる</button></header>
      {error && <p className="error" role="alert">{error}</p>}
      {message && <p className="error" role="alert">{message}</p>}
      {!data && !error && <p>読み込み中…</p>}
      {data && <>
        {current && <section>
          <p>{current.file} · {reading?.line} 行目{definition && `（${definition.name}）`}</p>
          {definition && toggle({ ...current, offset: 0 }, definition.kind === "class" ? "このクラス" : "この関数")}
          {(!definition || current.offset > 0) && toggle(current, "この行")}
        </section>}
        {reading && <p className="muted small">コードをクリックするか、コードにフォーカスして上下キーで行を選べます。</p>}
        <h3>しおり</h3>
        {list("bookmarks")}
        <header><h3>最近読んだ箇所（最大{LIMIT}件）</h3>
          {!!data.history.length && <button className="secondary small" onClick={() => save(() => ({ history: [] }))}>履歴をすべて削除</button>}
        </header>
        {list("history")}
      </>}
    </dialog>
  </>;
}

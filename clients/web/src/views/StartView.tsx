import { useEffect, useState } from "react";
import { api, ApiError, type MapHead } from "../api";
import { Status, useAsync } from "../useAsync";
import { FolderPicker } from "../components/FolderPicker";
import { nativeFolderPicker } from "../nativeDialog";

// 一覧の行のボタンで開く先。無ければ全体の画面（Issue #221）
export type OpenTarget = { view: "guide"; chapter?: string };

export function StartView({ onOpen }: { onOpen: (h: MapHead, to?: OpenTarget) => void }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const isUrl = (t: string) => /^[a-z]+:\/\/|^git@/.test(t);
  // アプリの中ではアプリの選択の窓、Mac のブラウザでは Finder の選択の窓を出す（Issue #125）。出せない機械では、画面の中のフォルダブラウザを開く
  const choose = async () => {
    const start = path.trim() && !isUrl(path.trim()) ? path.trim() : undefined;
    setChoosing(true);
    setError(undefined);
    try {
      // アプリの中ではアプリの選択の窓（ADR 0056）。ブラウザではサーバーに頼む
      const native = nativeFolderPicker();
      const got = native ? { path: await native(start) } : await api.chooseFolder(start);
      if (got.path) setPath(got.path);
    } catch (err) {
      if (err instanceof ApiError && err.code === "picker_unavailable") setPicking(true);
      else setError((err as Error).message);
    } finally {
      setChoosing(false);
    }
  };
  const [error, setError] = useState<string>();
  const maps = useAsync(() => api.listMaps(), []);
  // 削除（Issue #190）：確かめている id・消した id・結果の文
  const [asking, setAsking] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<string>>(() => new Set());
  const [removing, setRemoving] = useState(false);
  const [removed, setRemoved] = useState<{ ok: boolean; text: string } | null>(null);
  const remove = async (m: MapHead) => {
    setRemoving(true);
    try {
      await api.deleteMap(m.id);
      setGone((g) => new Set(g).add(m.id));
      setRemoved({ ok: true, text: `${m.name} を削除しました。` });
    } catch (e) {
      setRemoved({ ok: false, text: `${m.name} を削除できませんでした：${(e as Error).message}` });
    } finally {
      setRemoving(false);
      setAsking(null);
    }
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      onOpen(await api.createMap(path.trim()));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="start">
      <div className="start-hero">
        <h1>リポジトリを、本のように読む</h1>
        <p className="muted">URL か手元のフォルダを入れると、読む順番の決まった教科書にします。元のコードは動かさず、変えません。</p>
        <form onSubmit={submit} className="start-form">
          <label htmlFor="path" className="sr-only">
            リポジトリの URL またはローカルのフォルダ
          </label>
          <div className="start-ask">
            <input
              id="path"
              className="mono"
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="https://github.com/owner/repo　または　~/src/my-app"
              disabled={busy}
            />
            <button type="submit" className="primary" disabled={busy || !path.trim()}>
              読み込む
            </button>
          </div>
          <p className="start-alt small muted">
            手元のフォルダから選ぶ：
            <button type="button" className="linklike" onClick={choose} disabled={busy || choosing}>
              フォルダを選ぶ
            </button>
          </p>
          {choosing && (
            <p className="notice small" role="status">
              Finder の窓でフォルダを選んでください（窓が見えないときは、Dock や他の窓の後ろを見てください）。
            </p>
          )}
          {picking && (
            <FolderPicker
              start={path.trim() && !isUrl(path.trim()) ? path.trim() : undefined}
              onPick={(p) => {
                setPath(p);
                setPicking(false);
              }}
              onClose={() => setPicking(false)}
            />
          )}
        </form>
        {busy && (
          <p className="notice small" role="status">
            読み込んでいます。URL だと数十秒かかることがあります。
          </p>
        )}
        {error && <p className="error">{error}</p>}
      </div>
      <Status s={maps}>
        {(page) => {
          const shown = page.items.filter((m) => !gone.has(m.id));
          return (
            (shown.length > 0 || removed) && (
              <section className="repos">
                <h2>
                  読み込んだリポジトリ <span className="small muted">{shown.length} 件</span>
                </h2>
                {removed && (
                  <p className={removed.ok ? "notice small" : "error"} role="status">
                    {removed.text}
                  </p>
                )}
                {shown.length > 0 && (
                  <ul className="repo-list">
                    {shown.map((m) => (
                      <RepoRow
                        key={m.id}
                        m={m}
                        onOpen={onOpen}
                        asking={asking === m.id}
                        removing={removing}
                        onAsk={() => {
                          setRemoved(null);
                          setAsking(m.id);
                        }}
                        onCancel={() => setAsking(null)}
                        onRemove={() => void remove(m)}
                      />
                    ))}
                  </ul>
                )}
                <p className="small muted">「⋯」から削除できます。削除しても、元のリポジトリやフォルダは消えません。</p>
              </section>
            )
          );
        }}
      </Status>
    </main>
  );
}

// 頭文字の札の色（名前から決める。同じ名前はいつも同じ色）
const TILE = ["#2f4fd8", "#1f6b45", "#9a3d06", "#6b3fa0", "#0f6e7a", "#8a2846"];
const tileColor = (name: string) => TILE[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % TILE.length];

type Reading = { total: number; read: number; next?: string };

// ロードマップの進み具合：章の数と、読んだ印（course.read）。取れなければ undefined
function useReading(id: string): Reading | undefined | null {
  const [r, setR] = useState<Reading | undefined | null>(null);
  useEffect(() => {
    let alive = true;
    Promise.all([api.course(id), api.progress(id)]).then(
      ([c, p]) => {
        const raw = p.items["course.read"];
        const done = new Set(Array.isArray(raw) ? (raw as string[]) : []);
        const ids = c.chapters.map((ch) => ch.id);
        const read = ids.filter((x) => done.has(x)).length;
        if (alive) setR({ total: ids.length, read, next: ids.find((x) => !done.has(x)) });
      },
      () => alive && setR(undefined),
    );
    return () => {
      alive = false;
    };
  }, [id]);
  return r;
}

type RowProps = {
  m: MapHead;
  onOpen: (h: MapHead, to?: OpenTarget) => void;
  asking: boolean;
  removing: boolean;
  onAsk: () => void;
  onCancel: () => void;
  onRemove: () => void;
};

function RepoRow({ m, onOpen, asking, removing, onAsk, onCancel, onRemove }: RowProps) {
  const reading = useReading(m.id);
  const [menu, setMenu] = useState(false);
  const counts = `ファイル ${m.summary.files}・関数 ${m.summary.nodes.function ?? 0}・入口 ${m.summary.entry_points}`;
  const done = reading && reading.total > 0 && reading.read >= reading.total;
  let action: { label: string; to?: OpenTarget; primary: boolean };
  if (!reading || reading.total === 0) action = { label: "開く", primary: false };
  else if (done) action = { label: "開く", primary: false };
  else if (reading.read === 0) action = { label: "読み始める", to: { view: "guide" }, primary: false };
  else action = { label: "続きを読む", to: { view: "guide", chapter: reading.next }, primary: true };
  return (
    <li className="repo-item">
      <div className="repo-row">
        <span className="repo-tile" style={{ background: tileColor(m.name) }} aria-hidden="true">
          {[...m.name][0]?.toLowerCase()}
        </span>
        <button className="repo-main" onClick={() => onOpen(m)} title={m.origin?.source ?? m.root}>
          <span className="repo-name">{m.name}</span>
          <span className="repo-src mono">{m.origin?.source ?? m.root}</span>
        </button>
        <div className="repo-prog">
          {reading ? (
            <>
              <div className="repo-prog-head small">
                <span>ロードマップ</span>
                <span className="muted">
                  {reading.read} / {reading.total} 章
                </span>
              </div>
              <div className="repo-bar" aria-hidden="true">
                <i className={done ? "done" : undefined} style={{ width: `${reading.total ? (100 * reading.read) / reading.total : 0}%` }} />
              </div>
            </>
          ) : (
            <span className="small muted">{counts}</span>
          )}
        </div>
        <button className={action.primary ? "primary small" : "secondary small"} onClick={() => onOpen(m, action.to)}>
          {action.label}
        </button>
        <div className="repo-more">
          <button
            className="icon-btn"
            aria-label={`${m.name} のほかの操作`}
            aria-haspopup="menu"
            aria-expanded={menu}
            onClick={() => setMenu((v) => !v)}
          >
            ⋯
          </button>
          {menu && (
            <div className="repo-menu" role="menu">
              <button
                role="menuitem"
                onClick={() => {
                  setMenu(false);
                  onAsk();
                }}
              >
                削除
              </button>
            </div>
          )}
        </div>
      </div>
      {asking && (
        <div className="map-confirm" role="alertdialog" aria-labelledby={`del-${m.id}`}>
          <p id={`del-${m.id}`} className="strong">
            {m.name} を削除しますか？
          </p>
          <p className="small">
            Tansaku が持つコピー、読み込んだ結果、AI の解説、読んだ記録をまとめて消します。元のリポジトリやフォルダは消えません。もう一度読み込めば、また使えます。
          </p>
          <div className="row">
            <button className="danger" disabled={removing} onClick={onRemove}>
              削除する
            </button>
            <button className="secondary" disabled={removing} onClick={onCancel}>
              やめる
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

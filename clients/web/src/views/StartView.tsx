import { useState } from "react";
import { api, ApiError, type MapHead } from "../api";
import { Status, useAsync } from "../useAsync";
import { FolderPicker } from "../components/FolderPicker";

export function StartView({ onOpen }: { onOpen: (h: MapHead) => void }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const isUrl = (t: string) => /^[a-z]+:\/\/|^git@/.test(t);
  // Mac では Finder の選択の窓を出す（Issue #125）。出せない機械では、画面の中のフォルダブラウザを開く
  const choose = async () => {
    const start = path.trim() && !isUrl(path.trim()) ? path.trim() : undefined;
    setChoosing(true);
    setError(undefined);
    try {
      const got = await api.chooseFolder(start);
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
      <h1>リポジトリを読む</h1>
      <p className="muted">
        リポジトリの URL（GitHub など、git で取れるもの）か、手元のフォルダを入れると、コードを読み込みます。手元のフォルダは「フォルダを選ぶ」で開いて選べます。対象のコードは動かしません。
      </p>
      <form onSubmit={submit} className="start-form">
        <label htmlFor="path">リポジトリの URL またはローカルのフォルダ</label>
        <div className="row">
          <input
            id="path"
            className="mono grow"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="https://github.com/owner/repo.git または ~/src/my-app"
            disabled={busy}
          />
          <button type="button" className="secondary" onClick={choose} disabled={busy || choosing}>
            フォルダを選ぶ
          </button>
        </div>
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
        <button type="submit" className="primary" disabled={busy || !path.trim()}>
          読み込む
        </button>
      </form>
      {busy && (
        <p className="notice small" role="status">
          読み込んでいます。URL だと数十秒かかることがあります。
        </p>
      )}
      {error && <p className="error">{error}</p>}
      <Status s={maps}>
        {(page) =>
          (page.items.length > 0 || removed) && (
            <section>
              <h2>読み込んだリポジトリ</h2>
              {removed && (
                <p className={removed.ok ? "notice small" : "error"} role="status">
                  {removed.text}
                </p>
              )}
              <ul className="map-cards">
                {page.items
                  .filter((m) => !gone.has(m.id))
                  .map((m) => (
                    <li key={m.id} className="map-item">
                      <button className="map-card" onClick={() => onOpen(m)} title={m.origin?.source ?? m.root}>
                        <span className="map-name">{m.name}</span>
                        <span className="map-meta">
                          ファイル {m.summary.files}・関数 {m.summary.nodes.function ?? 0}・入口 {m.summary.entry_points}
                        </span>
                        <span className="map-root mono">{m.origin?.source ?? m.root}</span>
                      </button>
                      <button
                        className="map-delete secondary small"
                        aria-label={`${m.name} を削除`}
                        onClick={() => {
                          setRemoved(null);
                          setAsking(m.id);
                        }}
                      >
                        削除
                      </button>
                      {asking === m.id && (
                        <div className="map-confirm" role="alertdialog" aria-labelledby={`del-${m.id}`}>
                          <p id={`del-${m.id}`} className="strong">
                            {m.name} を削除しますか？
                          </p>
                          <p className="small">
                            Tansaku が持つコピー、読み込んだ結果、AI の解説、読んだ記録をまとめて消します。元のリポジトリやフォルダは消えません。もう一度読み込めば、また使えます。
                          </p>
                          <div className="row">
                            <button className="danger" disabled={removing} onClick={() => void remove(m)}>
                              削除する
                            </button>
                            <button className="secondary" disabled={removing} onClick={() => setAsking(null)}>
                              やめる
                            </button>
                          </div>
                        </div>
                      )}
                    </li>
                  ))}
              </ul>
            </section>
          )
        }
      </Status>
    </main>
  );
}

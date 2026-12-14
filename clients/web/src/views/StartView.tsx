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
          page.items.length > 0 && (
            <section>
              <h2>読み込んだリポジトリ</h2>
              <ul className="map-cards">
                {page.items.map((m) => (
                  <li key={m.id}>
                    <button className="map-card" onClick={() => onOpen(m)} title={m.root}>
                      <span className="map-name">{m.name}</span>
                      <span className="map-meta">
                        ファイル {m.summary.files}・関数 {m.summary.nodes.function ?? 0}・入口 {m.summary.entry_points}
                      </span>
                      <span className="map-root mono">{m.root}</span>
                    </button>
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

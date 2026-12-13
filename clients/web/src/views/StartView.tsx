import { useState } from "react";
import { api, type MapHead } from "../api";
import { Status, useAsync } from "../useAsync";

export function StartView({ onOpen }: { onOpen: (h: MapHead) => void }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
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
      <p className="muted">手元のフォルダを入れると、地図を作ります。対象のコードは動かしません。</p>
      <form onSubmit={submit} className="start-form">
        <label htmlFor="path">フォルダ</label>
        <input id="path" className="mono" value={path} onChange={(e) => setPath(e.target.value)} placeholder="~/src/my-app" />
        <button type="submit" className="primary" disabled={busy || !path.trim()}>
          {busy ? "地図を作っています…" : "地図を作る"}
        </button>
      </form>
      {error && <p className="error">{error}</p>}
      <Status s={maps}>
        {(page) =>
          page.items.length > 0 && (
            <section>
              <h2>作った地図</h2>
              <ul className="plain">
                {page.items.map((m) => (
                  <li key={m.id}>
                    <button className="linklike" onClick={() => onOpen(m)}>
                      {m.name}
                    </button>{" "}
                    <span className="mono muted small">{m.root}</span>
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

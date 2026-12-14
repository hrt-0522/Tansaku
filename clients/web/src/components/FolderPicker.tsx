// 手元のフォルダを開いて選ぶ（Issue #123、ADR 0046）。ブラウザのフォルダ選択は絶対パスを返さないので、
// 手元のサーバーにフォルダの一覧を聞いてたどる。ファイルは出さず、リポジトリらしいフォルダに印を付ける。
import { useEffect, useState } from "react";
import { api, type DirList } from "../api";

export function FolderPicker({ start, onPick, onClose }: { start?: string; onPick: (path: string) => void; onClose: () => void }) {
  const [at, setAt] = useState<string | undefined>(start);
  const [list, setList] = useState<DirList>();
  const [error, setError] = useState<string>();
  useEffect(() => {
    let alive = true;
    setError(undefined);
    api.dirs(at).then(
      (d) => alive && setList(d),
      (e: Error) => {
        if (!alive) return;
        setError(e.message);
        if (at) setAt(undefined); // 入力欄の場所が無ければホームから
      },
    );
    return () => {
      alive = false;
    };
  }, [at]);
  return (
    <div className="folder-picker card" role="dialog" aria-label="フォルダを選ぶ">
      <div className="picker-head">
        <button type="button" className="secondary small" disabled={!list?.parent} onClick={() => list?.parent && setAt(list.parent)} aria-label="上のフォルダへ">
          ↑ 上へ
        </button>
        <span className="mono small wrap">{list?.path ?? "…"}</span>
      </div>
      {error && <p className="error small">{error}</p>}
      <ul className="plain picker-list">
        {list?.items.length === 0 && <li className="small muted">中にフォルダはありません。</li>}
        {list?.items.map((d) => (
          <li key={d.path}>
            <button type="button" className="picker-item" onClick={() => setAt(d.path)}>
              📁 <span className="mono">{d.name}</span>
              {d.repo && <span className="pill prog">リポジトリ</span>}
            </button>
          </li>
        ))}
      </ul>
      <div className="row">
        <button type="button" className="primary" disabled={!list} onClick={() => list && onPick(list.path)}>
          このフォルダを使う
        </button>
        <button type="button" className="linklike small" onClick={onClose}>
          閉じる
        </button>
      </div>
    </div>
  );
}

import type { MapHead } from "../api";

// 上の帯：読み取れていることが分かる数をいつも出す（FR-UI-03）
export function TopBar({ head, onHome }: { head?: MapHead; onHome: () => void }) {
  const s = head?.summary;
  const unresolved = s?.calls.unresolved ?? 0;
  return (
    <header className="topbar">
      <button className="brand" onClick={onHome} aria-label="Tansaku の最初の画面へ">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="M16.5 16.5L21 21" />
        </svg>
        <strong>Tansaku</strong>
      </button>
      {head && (
        <div className="repo">
          <span className="mono">{head.name}</span>
          <span className="mono muted small">{head.root}</span>
        </div>
      )}
      {s && (
        <div className="badges">
          <span className="badge ok">ファイル {s.files} を読めた</span>
          <span className="badge">関数 {s.nodes.function ?? 0} · クラス {s.nodes.class ?? 0}</span>
          <span className="badge">入口 {s.entry_points}</span>
          <span className={`badge ${s.unreached_functions ? "warn" : "ok"}`}>届かない関数 {s.unreached_functions}</span>
          <span className={`badge ${unresolved ? "warn" : "ok"}`}>結べない呼び出し {unresolved}</span>
        </div>
      )}
    </header>
  );
}

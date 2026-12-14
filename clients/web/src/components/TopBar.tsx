import type { MapHead } from "../api";

// 上の帯：読み取れていることが分かる数をいつも出す（FR-UI-03）。場所は長いので title に全部持つ
type Props = { head?: MapHead; onHome: () => void; onSettings: () => void; onGaps?: (tab: "unreached" | "unresolved") => void };

export function TopBar({ head, onHome, onSettings, onGaps }: Props) {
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
        <div className="repo" title={head.root}>
          <span className="repo-name">{head.name}</span>
          <button
            className="loc mono"
            aria-label="リポジトリの場所をコピー"
            onClick={() => navigator.clipboard?.writeText(head.root)}
          >
            場所をコピー
          </button>
        </div>
      )}
      {s && (
        <div className="badges">
          <span className="badge ok" title={`ファイル ${s.files} を読めた`}>ファイル {s.files}<span className="long"> を読めた</span></span>
          <span className="badge">関数 {s.nodes.function ?? 0}<span className="long"> · クラス {s.nodes.class ?? 0}</span></span>
          <span className="badge">入口 {s.entry_points}</span>
          <button
            className={`badge badge-btn ${s.unreached_functions ? "warn" : "ok"}`}
            title="どの入口からも届かない関数の一覧と、その手がかりを開く"
            onClick={() => onGaps?.("unreached")}
          >
            届かない<span className="long">関数</span> {s.unreached_functions}
          </button>
          <button
            className={`badge badge-btn ${unresolved ? "warn" : "ok"}`}
            title="行き先を決められなかった呼び出しの一覧と、その理由を開く"
            onClick={() => onGaps?.("unresolved")}
          >
            結べない<span className="long">呼び出し</span> {unresolved}
          </button>
        </div>
      )}
      <button className="settings-btn" onClick={onSettings} aria-label="設定（Claude とつなぐ）">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1" />
        </svg>
        設定
      </button>
    </header>
  );
}

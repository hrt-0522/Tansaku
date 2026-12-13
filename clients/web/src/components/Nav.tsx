import type { ViewId } from "../route";

export const NAV: { id: ViewId; label: string; sub: string }[] = [
  { id: "roadmap", label: "読み方ロードマップ", sub: "迷ったらここから" },
  { id: "arch", label: "アーキテクチャと責務", sub: "層と、モジュールの役目" },
  { id: "features", label: "機能一覧", sub: "見たい機能を選ぶ" },
  { id: "entries", label: "エントリーポイント", sub: "機械的に洗い出した入口" },
  { id: "flow", label: "処理フローの追跡", sub: "入口からの流れを段で" },
  { id: "io", label: "入出力と依存関係", sub: "何を受け、何を返し、何に頼るか" },
];

export function Nav({ current, onSelect }: { current: ViewId; onSelect: (v: ViewId) => void }) {
  return (
    <nav className="nav" aria-label="見方">
      <div className="nav-head">見方</div>
      {NAV.map((n) => (
        <button
          key={n.id}
          data-view={n.id}
          className="nav-item"
          aria-current={current === n.id ? "page" : undefined}
          onClick={() => onSelect(n.id)}
        >
          <span className="nav-label">{n.label}</span>
          <span className="nav-sub">{n.sub}</span>
        </button>
      ))}
      <hr />
      <button className="nav-item" disabled data-view="quiz">
        <span className="nav-label">
          問題モード <span className="pill">あとで</span>
        </span>
      </button>
      <button
        className="nav-item"
        data-view="settings"
        aria-current={current === "settings" ? "page" : undefined}
        onClick={() => onSelect("settings")}
      >
        <span className="nav-label">設定（LLM の認証）</span>
      </button>
      <p className="nav-foot">
        迷ったら、上から順に。
        <br />
        見たい機能があれば「機能一覧」から。
      </p>
    </nav>
  );
}

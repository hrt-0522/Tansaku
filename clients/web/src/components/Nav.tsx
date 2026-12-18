import type { ViewId } from "../route";

export const OVERVIEW = { id: "overview" as ViewId, label: "概要", sub: "目的と全体の形" };
export const GUIDE = { id: "guide" as ViewId, label: "ロードマップ", sub: "章を順に、コードを読み解く" };

// 資料：自分で調べるための補足。ロードマップより一段下に置く（Issue #140）
export const NAV: { id: ViewId; label: string; sub: string }[] = [
  { id: "arch", label: "アーキテクチャと責務", sub: "層とモジュールの役目" },
  { id: "features", label: "機能一覧", sub: "見たい機能を選ぶ" },
  { id: "entries", label: "エントリーポイント", sub: "このコードの入口をすべて" },
  { id: "flow", label: "処理フローの追跡", sub: "入口から呼ばれる順に" },
  { id: "io", label: "入出力と依存関係", sub: "受け取るもの・頼るもの" },
  { id: "roadmap", label: "入口のえらび方", sub: "少ない入口で多くを覆う順" },
];

export function Nav({ current, onSelect }: { current: ViewId; onSelect: (v: ViewId) => void }) {
  return (
    <nav className="nav" aria-label="見方">
      <button
        data-view={OVERVIEW.id}
        className="nav-item guide-item"
        aria-current={current === OVERVIEW.id ? "page" : undefined}
        onClick={() => onSelect(OVERVIEW.id)}
      >
        <span className="nav-label">{OVERVIEW.label}</span>
        <span className="nav-sub">{OVERVIEW.sub}</span>
      </button>
      <button
        data-view={GUIDE.id}
        className="nav-item guide-item"
        aria-current={current === GUIDE.id ? "page" : undefined}
        onClick={() => onSelect(GUIDE.id)}
      >
        <span className="nav-label">{GUIDE.label}</span>
        <span className="nav-sub">{GUIDE.sub}</span>
      </button>
      <button
        data-view="code"
        className="nav-item"
        aria-current={current === "code" ? "page" : undefined}
        onClick={() => onSelect("code")}
      >
        <span className="nav-label">コードを読む</span>
        <span className="nav-sub">ファイルと定義を行き来する</span>
      </button>
      <div className="nav-group" role="group" aria-label="資料（自分で調べる）">
        <div className="nav-head">資料（自分で調べる）</div>
        {NAV.map((n) => (
          <button
            key={n.id}
            data-view={n.id}
            className="nav-item nav-child"
            aria-current={current === n.id ? "page" : undefined}
            onClick={() => onSelect(n.id)}
          >
            <span className="nav-label">{n.label}</span>
            <span className="nav-sub">{n.sub}</span>
          </button>
        ))}
      </div>
      <button
        className="nav-item"
        data-view="changes"
        aria-current={current === "changes" ? "page" : undefined}
        onClick={() => onSelect("changes")}
      >
        <span className="nav-label">前回からの変更</span>
        <span className="nav-sub">追加・変更・削除を確認</span>
      </button>
      <hr />
      <button
        className="nav-item"
        data-view="quiz"
        aria-current={current === "quiz" ? "page" : undefined}
        onClick={() => onSelect("quiz")}
      >
        <span className="nav-label">問題モード</span>
        <span className="nav-sub">予想してから確かめる</span>
      </button>
      <button
        className="nav-item"
        data-view="settings"
        aria-current={current === "settings" ? "page" : undefined}
        onClick={() => onSelect("settings")}
      >
        <span className="nav-label">設定（AI の送信先）</span>
      </button>
      <p className="nav-foot">
        迷ったら「ロードマップ」の第 0 章から。
        <br />
        資料は、調べたいときに開く。
      </p>
    </nav>
  );
}

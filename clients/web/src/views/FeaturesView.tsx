import { useState } from "react";
import { api, type Feature } from "../api";
import { Status, useAsync } from "../useAsync";

// 機能は表で出す。本体を上に、届く関数の多い順。テスト・見本・スパイクは畳んでおく
const byReach = (a: Feature, b: Feature) => b.reach - a.reach || a.module.localeCompare(b.module);

export function FeaturesView({ mapId, onFlow }: { mapId: string; onFlow: (entry: string) => void }) {
  const s = useAsync(() => api.features(mapId), [mapId]);
  return (
    <Status s={s}>
      {(page) => {
        const main = page.items.filter((f) => !f.aside).sort(byReach);
        const aside = page.items.filter((f) => f.aside).sort(byReach);
        const entries = page.items.reduce((n, f) => n + f.entries.length, 0);
        return (
          <>
            <div className="view-head">
              <h1>機能一覧</h1>
              <p className="muted">
                入口を、入口のあるモジュールでまとめました。本体の機能 {main.length}、テスト・見本・スパイク {aside.length}。{entries}{" "}
                の入口は、どれもどこかに入っています。届く関数が多いほど、大きな機能です。
              </p>
            </div>
            <FeatureTable label="本体の機能" items={main} onFlow={onFlow} />
            {aside.length > 0 && (
              <details className="aside-box">
                <summary>テスト・見本・スパイク {aside.length}</summary>
                <FeatureTable label="テスト・見本・スパイクの機能" items={aside} onFlow={onFlow} />
              </details>
            )}
          </>
        );
      }}
    </Status>
  );
}

function FeatureTable({ label, items, onFlow }: { label: string; items: Feature[]; onFlow: (e: string) => void }) {
  const [open, setOpen] = useState<string>();
  if (items.length === 0) return <p className="muted small">{label}はありません。</p>;
  return (
    <div className="table-box">
      <table aria-label={label}>
        <thead>
          <tr>
            <th>機能</th>
            <th className="num">入口</th>
            <th className="num">届く関数</th>
            <th>種類</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((f) => (
            <FeatureRow key={f.id} f={f} open={open === f.id} onOpen={() => setOpen(open === f.id ? undefined : f.id)} onFlow={onFlow} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FeatureRow({ f, open, onOpen, onFlow }: { f: Feature; open: boolean; onOpen: () => void; onFlow: (e: string) => void }) {
  return (
    <>
      <tr>
        <td>
          <span className="feature-name">{f.name}</span>
          {f.named_by === "llm" && <span className="pill ai">AI が付けた名前</span>}
          <span className="mono small muted wrap block">{f.module}</span>
        </td>
        <td className="num">{f.entries.length}</td>
        <td className="num">{f.reach}</td>
        <td className="small">{f.framework}</td>
        <td className="nowrap">
          {f.entries.length === 1 ? (
            <button className="linklike small" onClick={() => onFlow(f.entries[0])}>
              流れを読む
            </button>
          ) : (
            <button className="linklike small" aria-expanded={open} onClick={onOpen}>
              入口 {f.entries.length} から選ぶ
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr className="sub">
          <td colSpan={5}>
            <ul className="plain">
              {f.entries.map((e) => (
                <li key={e}>
                  <button className="linklike mono small" onClick={() => onFlow(e)}>
                    {e.slice(f.module.length + 1) || e}
                  </button>
                </li>
              ))}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}

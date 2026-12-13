import { useState } from "react";
import { api } from "../api";
import { Status, useAsync } from "../useAsync";

export function FeaturesView({ mapId, onFlow }: { mapId: string; onFlow: (entry: string) => void }) {
  const s = useAsync(() => api.features(mapId), [mapId]);
  const [open, setOpen] = useState<string>();
  return (
    <Status s={s}>
      {(page) => {
        const entries = page.items.reduce((n, f) => n + f.entries.length, 0);
        return (
          <>
            <div className="view-head">
              <h1>機能一覧</h1>
              <p className="muted">
                入口を、入口のあるモジュールでまとめて {page.total} の機能にしました。{entries} の入口は、どれもどれかの機能に入っています。
              </p>
            </div>
            <div className="grid wide">
              {page.items.map((f) => (
                <section key={f.id} className="card feature">
                  <div className="card-title">
                    <h2>{f.name}</h2>
                    <span className={`pill ${f.named_by === "llm" ? "ai" : "prog"}`}>
                      {f.named_by === "llm" ? "AI が付けた名前" : "モジュールの名前"}
                    </span>
                  </div>
                  <span className="mono small muted">{f.module}</span>
                  <span className="small">
                    {f.framework} · 入口 {f.entries.length} · 届く関数 {f.reach}
                  </span>
                  {f.entries.length === 1 ? (
                    <button className="secondary" onClick={() => onFlow(f.entries[0])}>
                      流れを読む
                    </button>
                  ) : (
                    <button className="secondary" aria-expanded={open === f.id} onClick={() => setOpen(open === f.id ? undefined : f.id)}>
                      入口を選ぶ
                    </button>
                  )}
                  {open === f.id && (
                    <ul className="plain">
                      {f.entries.map((e) => (
                        <li key={e}>
                          <button className="linklike mono small" onClick={() => onFlow(e)}>
                            {e.slice(f.module.length + 1) || e}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              ))}
            </div>
          </>
        );
      }}
    </Status>
  );
}

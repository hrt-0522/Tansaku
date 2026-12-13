import { useState } from "react";
import { api } from "../api";
import { Status, useAsync } from "../useAsync";

const SHOW = 8;

export function ArchView({ mapId }: { mapId: string }) {
  const s = useAsync(() => api.layers(mapId), [mapId]);
  const [open, setOpen] = useState<string[]>([]);
  return (
    <Status s={s}>
      {(v) => (
        <>
          <div className="view-head">
            <h1>アーキテクチャと責務</h1>
            <p className="muted">
              モジュールを、入口と名前の決まりで層に分けました（プログラム）。層の向きに逆らう呼び出しは {v.violations.length} 本です。
            </p>
          </div>
          <div className="grid">
            {v.layers
              .filter((ly) => ly.modules.length > 0)
              .map((ly) => {
                const all = open.includes(ly.id);
                const mods = all ? ly.modules : ly.modules.slice(0, SHOW);
                return (
                  <section key={ly.id} className="card">
                    <div className="card-title">
                      <h2>{ly.title}</h2>
                      <span className="small muted">{ly.modules.length} モジュール</span>
                    </div>
                    <p className="small">{ly.role}</p>
                    {ly.id !== "unclassified" && (
                      <span className={`pill ${ly.by === "llm" ? "ai" : "prog"}`}>{ly.by === "llm" ? "AI が分けた" : "決まりで分けた"}</span>
                    )}
                    <ul className="mods">
                      {mods.map((m) => (
                        <li key={m} className="mono small">
                          {m}
                        </li>
                      ))}
                    </ul>
                    {ly.modules.length > SHOW && !all && (
                      <button className="more" onClick={() => setOpen([...open, ly.id])}>
                        ほか {ly.modules.length - SHOW} 件を見る
                      </button>
                    )}
                  </section>
                );
              })}
          </div>
          {v.violations.length > 0 && (
            <section className="card">
              <h2>層の向きに逆らう呼び出し</h2>
              <ul className="plain">
                {v.violations.map((x) => (
                  <li key={`${x.src}-${x.dst}-${x.line}`} className="mono small">
                    {x.src} → {x.dst}（{x.src_layer} → {x.dst_layer}、行 {x.line}）
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </Status>
  );
}

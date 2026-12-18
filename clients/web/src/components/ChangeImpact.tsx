import { useState } from "react";
import { api, type ImpactCaller, type ImpactSite } from "../api";
import { Status, useAsync } from "../useAsync";
import "./ChangeImpact.css";

type Props = { mapId: string; target: ImpactSite; onGo: (file: string, line: number) => void };

export function ChangeImpact(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <div className="change-impact small">
      <button className="impact-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "変更の影響を閉じる" : "変更の影響を調べる"}
      </button>
      {open && <Results {...props} />}
    </div>
  );
}

function Results({ mapId, target, onGo }: Props) {
  const result = useAsync(() => api.impact(mapId, target.id), [mapId, target.id]);
  const source = (site: ImpactSite) => (
    <button className="linklike mono" onClick={() => onGo(site.file, site.line)}>
      {site.id}<br />
      <span className="muted">{site.file}:{site.line}</span>
    </button>
  );

  function routes(caller: ImpactCaller, label: string) {
    const paths = caller.paths.map(path => ({
      path, candidate: path.some(step => step.status === "candidate"),
    }));
    return (
      <details>
        <summary>
          {label} · {paths.length} 経路
          {paths.some(p => p.candidate) && <span className="impact-note">{paths.every(p => p.candidate) ? "候補" : "候補あり"}</span>}
        </summary>
        {paths.map(({ path, candidate }, i) => (
          <div className="impact-route" key={i}>
            <strong>経路 {i + 1}（{candidate ? "候補を含む" : "解決済み"}）</strong>
            {path.map(step => (
              <div key={step.id}>
                {source(step)}
                <div className="muted">↓ {step.status === "candidate" ? "候補" : "解決済み"}</div>
              </div>
            ))}
            {source(target)}
          </div>
        ))}
      </details>
    );
  }

  return (
    <Status s={result}>{data => (
      <section aria-label="変更の影響">
        <p>実行時には通らない経路もあります。経路を開き、名前を押すとソースに移れます。</p>
        {data.truncated && <p role="status" className="impact-note">探索・表示の上限に達したため、一部の結果だけを表示しています。</p>}
        <h4>影響しうる入口 {data.entries.length}</h4>
        {!data.entries.length && <p className="muted">調べた範囲に入口はありません。</p>}
        {data.entries.map((entry, i) => {
          const caller = data.callers.find(c => c.id === entry.node_id);
          const label = [entry.method, entry.path, entry.node_id].filter(Boolean).join(" ");
          return <div key={i}>{caller ? routes(caller, label) : <>{label}（選択中の入口）{source(target)}</>}</div>;
        })}
        {["直接", "間接"].map((kind, i) => {
          const group = data.callers.filter(c => i === 0 ? c.depth === 1 : c.depth > 1);
          return (
            <div key={kind}>
              <h4>{kind}の呼び元 {group.length}</h4>
              {group.map(c => <div key={c.id}>{routes(c, c.id)}</div>)}
            </div>
          );
        })}
        {data.unresolved.length > 0 && (
          <>
            <h4>未解決（結べない） {data.unresolved.length}</h4>
            <p>選択した関数と呼び元の中で、呼び先が分からない箇所です。経路には含めていません。</p>
            {data.unresolved.map((site, i) => <div key={i}>{source(site)}</div>)}
          </>
        )}
      </section>
    )}</Status>
  );
}

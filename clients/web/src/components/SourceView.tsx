// 本物のソースを行番号つきで出す。見る範囲（focus）を光らせ、そこまでスクロールする
import { useEffect, useMemo, useRef } from "react";
import { api, type SourceLines } from "../api";
import { highlightLines } from "../highlight";
import { Status, useAsync } from "../useAsync";

type Props = { mapId: string; file: string; focus?: [number, number]; title?: string };

const WINDOW = 2500; // サーバーは一度に 3000 行まで返す。深いところは少し前から取る

export function SourceView({ mapId, file, focus, title }: Props) {
  const from = focus && focus[0] > WINDOW ? focus[0] - 20 : undefined;
  const s = useAsync(() => (from ? api.source(mapId, file, from) : api.source(mapId, file)), [mapId, file, from]);
  const box = useRef<HTMLDivElement>(null);
  // 次のファイルを読み込む間も、前のコードを出したままにする（欄が縮んでがたつかないように。Issue #214）
  const last = useRef<SourceLines | null>(null);
  if (s.data) last.current = s.data;
  const stale = s.loading && last.current !== null;
  useEffect(() => {
    const el = box.current?.querySelector("tr.hl");
    if (el && box.current) {
      box.current.scrollTop = (el as HTMLElement).offsetTop - 40;
    }
  }, [s.data, focus?.[0]]);
  return (
    <section className="source" aria-label="ソース">
      <div className="source-head">
        {title && <strong className="small">{title}</strong>}
        <span className="mono small wrap">{file}</span>
        {s.data && s.data.end < s.data.total && (
          <span className="small muted">
            {s.data.start}–{s.data.end} 行 / {s.data.total}
          </span>
        )}
      </div>
      <div className={`source-body${stale ? " stale" : ""}`} ref={box}>
        {stale && last.current ? (
          <Code src={last.current} />
        ) : (
          <Status s={s}>{(src) => <Code src={src} focus={focus} />}</Status>
        )}
      </div>
    </section>
  );
}

function Code({ src, focus }: { src: SourceLines; focus?: [number, number] }) {
  // highlightLines は中身を逃がした HTML を返す（highlight.ts）
  const html = useMemo(() => highlightLines(src.lines, src.file), [src]);
  return (
    <table className="code hljs-light">
      <tbody>
        {html.map((h, i) => {
          const n = src.start + i;
          const hl = !!focus && n >= focus[0] && n <= focus[1];
          return (
            <tr key={n} className={hl ? "hl" : undefined}>
              <td className="ln">{n}</td>
              <td className="tx" dangerouslySetInnerHTML={{ __html: h || " " }} />
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

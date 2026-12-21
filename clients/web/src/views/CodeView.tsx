// コードの見方（エディター。Issue #105）。ファイルの木から開き、呼び出しの名前を押して定義へ移る。
// いる行の関数の「呼ぶ元」「呼ぶ先」を横に出す。開いているファイルと行は URL に持つので、
// ブラウザの戻る・進むでそのまま行き来できる。
import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { sourceStart, type Reading } from "../readingPlaces";
import { ReadingPlaces } from "../components/ReadingPlaces";
import { api, type CallRef, type FileEntry, type Outline } from "../api";
import { highlightLines, linkify } from "../highlight";
import { Status, useAsync } from "../useAsync";
import { Splitter, usePaneWidth } from "../components/Splitter";
import { ChangeImpact } from "../components/ChangeImpact";
import { ClassInside, FunctionInside } from "../components/Inside";

type Props = { mapId: string; file?: string; line?: number; onGo: (file: string, line?: number) => void };

const STATUS: Record<string, string> = { unresolved: "結べない", candidate: "候補", external: "外のライブラリ" };

export function CodeView({ mapId, file, line, onGo }: Props) {
  const files = useAsync(() => api.files(mapId), [mapId]);
  // 仕切りの幅（Issue #121）。つかむか矢印キーで変え、ブラウザに覚えておく。ソースが狭くなりすぎないよう、両側は 35% まで
  const [treeW, setTreeW] = usePaneWidth("code-tree", 210, 140, 600);
  const [sideW, setSideW] = usePaneWidth("code-side", 280, 180, 640);
  const sideSplit = <Splitter label="「この関数」の幅" value={sideW} min={180} max={640} onChange={setSideW} reverse />;
  return (
    <div className="code-view" style={{ gridTemplateColumns: `min(${treeW}px, 35%) 6px minmax(0, 1fr) 6px min(${sideW}px, 35%)` }}>
      <nav className="code-files" aria-label="ファイル">
        <Status s={files}>{(f) => <FileTree items={f.items} current={file} onOpen={(p) => onGo(p)} />}</Status>
      </nav>
      <Splitter label="ファイルの木の幅" value={treeW} min={140} max={600} onChange={setTreeW} />
      {file ? (
        <Editor key={JSON.stringify([mapId, file])} mapId={mapId} file={file} line={line} onGo={onGo} split={sideSplit} />
      ) : (
        <div className="code-empty">
          <h1>コードを読む</h1>
          <ReadingPlaces key={mapId} mapId={mapId} onResume={r => onGo(r.src.file, r.line)} />
          <p className="muted">左の木からファイルを選ぶと、ここにソースを出します。</p>
          <p className="muted">
            ソースの中の青い名前は、行き先が分かっている呼び出しです。押すと定義へ移ります。橙の点線は、行き先が決まらなかった呼び出しです。
            右には、今いる関数を呼んでいるところと、その関数が呼ぶものを出します。ブラウザの戻る・進むで、来た道を行き来できます。
          </p>
        </div>
      )}
    </div>
  );
}

type Dir = { name: string; path: string; dirs: Dir[]; files: FileEntry[] };

function buildTree(items: FileEntry[]): Dir {
  const root: Dir = { name: "", path: "", dirs: [], files: [] };
  for (const f of items) {
    const parts = f.path.split("/");
    let cur = root;
    for (const p of parts.slice(0, -1)) {
      const path = `${cur.path}${p}/`;
      let next = cur.dirs.find((d) => d.name === p);
      if (!next) {
        next = { name: p, path, dirs: [], files: [] };
        cur.dirs.push(next);
      }
      cur = next;
    }
    cur.files.push(f);
  }
  return root;
}

function FileTree({ items, current, onOpen }: { items: FileEntry[]; current?: string; onOpen: (path: string) => void }) {
  const [q, setQ] = useState("");
  const shown = q ? items.filter((f) => f.path.toLowerCase().includes(q.toLowerCase())) : items;
  const tree = useMemo(() => buildTree(shown), [shown]);
  return (
    <>
      <input className="search small" aria-label="ファイルを探す" placeholder="ファイルを探す" value={q} onChange={(e) => setQ(e.target.value)} />
      <DirView dir={tree} depth={0} current={current} onOpen={onOpen} open={!!q} />
    </>
  );
}

function DirView({ dir, depth, current, onOpen, open }: { dir: Dir; depth: number; current?: string; onOpen: (p: string) => void; open: boolean }) {
  return (
    <ul className={depth > 0 ? "ftree nested" : "ftree"}>
      {dir.dirs.map((d) => (
        <Folder key={d.path} dir={d} depth={depth} current={current} onOpen={onOpen} open={open || (!!current && current.startsWith(d.path))} />
      ))}
      {dir.files.map((f) => (
        <li key={f.path}>
          <button
            className={`fitem${f.path === current ? " current" : ""}${f.aside ? " aside" : ""}`}
            aria-current={f.path === current ? "true" : undefined}
            title={f.path}
            onClick={() => onOpen(f.path)}
          >
            {f.path.split("/").slice(-1)[0]}
          </button>
        </li>
      ))}
    </ul>
  );
}

function Folder({ dir, depth, current, onOpen, open }: { dir: Dir; depth: number; current?: string; onOpen: (p: string) => void; open: boolean }) {
  const [isOpen, setOpen] = useState(open || depth < 1);
  useEffect(() => {
    if (open) setOpen(true);
  }, [open]);
  return (
    <li>
      <button
        className={`fdir${current?.startsWith(dir.path) ? " has-current" : ""}`}
        aria-expanded={isOpen}
        onClick={() => setOpen(!isOpen)}
      >
        <span className="twisty" aria-hidden="true">
          {isOpen ? "▾" : "▸"}
        </span>
        {dir.name}
      </button>
      {isOpen && <DirView dir={dir} depth={depth + 1} current={current} onOpen={onOpen} open={open} />}
    </li>
  );
}

// 呼び出しの名前：raw の最後の部分（svc.place なら place）
const callName = (raw: string | null) => (raw ?? "").replace(/\(.*$/, "").split(".").slice(-1)[0];

function Editor({ mapId, file, line, onGo, split }: { mapId: string; file: string; line?: number; onGo: Props["onGo"]; split: ReactNode }) {
  const start = sourceStart(line);
  const loaded = useAsync(() => api.source(mapId, file, start), [mapId, file, start]);
  const definitions = useAsync(() => api.outline(mapId, file), [mapId, file]);
  // 同じファイルなら再開時に照合した内容をそのまま表示する。
  const [resumed, setResumed] = useState<Reading>();
  const useResumed = resumed && resumed.src.start <= (line ?? 1) && (line ?? 1) <= resumed.src.end;
  const src = useResumed ? { data: resumed.src, loading: false } : loaded;
  const outline = useResumed ? { data: resumed.outline, loading: false } : definitions;
  const [cursor, setCursor] = useState<number | undefined>(line);
  useEffect(() => setCursor(line), [line]);
  const here = useMemo(() => innermost(outline.data, cursor ?? 0), [outline.data, cursor]);
  const reading = useMemo(() => src.data && outline.data
    ? { src: src.data, outline: outline.data, line: cursor ?? 1 }
    : undefined, [src.data, outline.data, cursor]);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current?.querySelector(`tr[data-n="${line ?? 1}"]`) as HTMLElement | null;
    if (el && box.current) {
      box.current.scrollTop = Math.max(0, el.offsetTop - 80);
    }
  }, [src.data, line]);

  const calls = outline.data?.calls ?? [];
  const html = useMemo(() => {
    if (!src.data) return [];
    const lines = highlightLines(src.data.lines, file);
    return lines.map((h, i) => {
      const n = src.data!.start + i;
      let out = h;
      const seen = new Set<string>();
      calls.forEach((c, k) => {
        if (c.line !== n || c.kind !== "calls") return;
        const name = file.endsWith(".rs") ? c.raw?.split(/::|\./).pop()?.replace(/!$/, "") : /\.tsx?$/.test(file) ? c.raw?.split(".").pop() : callName(c.raw);
        if (!name || seen.has(name)) return;
        seen.add(name);
        const cls = c.dst_file ? `xref ${c.status}` : `xref ${c.status} nolink`;
        const tip = c.dst ? `${c.dst}（押すと定義へ）` : `${STATUS[c.status] ?? c.status}${c.reason ? `：${c.reason}` : ""}`;
        out = linkify(out, name, `role="link" tabindex="0" data-k="${k}" class="${cls}" title="${tip.replace(/"/g, "&quot;")}"`);
      });
      return out;
    });
  }, [src.data, calls, file]);

  const onClick = (e: MouseEvent) => {
    const a = (e.target as HTMLElement).closest("a.xref") as HTMLElement | null;
    if (a) {
      const c = calls[Number(a.dataset.k)];
      if (c?.dst_file) onGo(c.dst_file, c.dst_line ?? 1);
      return;
    }
    const tr = (e.target as HTMLElement).closest("tr[data-n]") as HTMLElement | null;
    if (tr) setCursor(Number(tr.dataset.n));
  };

  return (
    <>
      <section className="code-main">
        <div className="code-bar">
          <button className="icon-btn" onClick={() => history.back()} aria-label="戻る" title="戻る">
            ←
          </button>
          <button className="icon-btn" onClick={() => history.forward()} aria-label="進む" title="進む">
            →
          </button>
          <ReadingPlaces mapId={mapId} reading={reading} onResume={r => {
            if (r.src.file === file) {
              setResumed(r);
              setCursor(r.line);
            }
            onGo(r.src.file, r.line);
          }} />
          <Crumbs file={file} outline={outline.data} cursor={cursor} onGo={(l) => onGo(file, l)} />
        </div>
        <div className="code-body" ref={box} onClick={onClick} tabIndex={0} aria-label="コード（上下キーで行を選択）"
          onKeyDown={e => {
            if (e.target !== e.currentTarget || !src.data || !["ArrowUp", "ArrowDown"].includes(e.key)) return;
            e.preventDefault();
            const n = Math.max(src.data.start, Math.min(src.data.end, (cursor ?? 1) + (e.key === "ArrowDown" ? 1 : -1)));
            setCursor(n);
            box.current?.querySelector(`tr[data-n="${n}"]`)?.scrollIntoView?.({ block: "nearest" });
          }}>
          <Status s={src}>
            {(s) => (
              <table className="code hljs-light">
                <tbody>
                  {html.map((h, i) => {
                    const n = s.start + i;
                    const inHere = here && n >= here.line && n <= here.line_end;
                    return (
                      <tr key={n} data-n={n} className={`${n === cursor ? "hl" : ""}${inHere ? " here" : ""}`}>
                        <td className="ln">{n}</td>
                        <td className="tx" dangerouslySetInnerHTML={{ __html: h || " " }} />
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Status>
        </div>
      </section>
      {split}
      <aside className="code-side" aria-label="この関数">
        {here?.kind === "class" ? (
          <ClassSide mapId={mapId} node={here.id} onGo={(l) => onGo(file, l)} />
        ) : here ? (
          <Side mapId={mapId} node={here.id} onGo={onGo} />
        ) : (
          <FileDefs outline={outline.data} onGo={(l) => onGo(file, l)} />
        )}
      </aside>
    </>
  );
}

// パンくず（Issue #135）：フォルダ › ファイル › クラス › メソッド。今いる行を含む定義を、外から順に
function Crumbs({ file, outline, cursor, onGo }: { file: string; outline?: Outline; cursor?: number; onGo: (line: number) => void }) {
  const parts = file.split("/");
  const n = cursor ?? 0;
  const chain = (outline?.defs ?? [])
    .filter((d) => n >= d.line && n <= d.line_end)
    .sort((a, b) => a.line - b.line || b.line_end - a.line_end);
  return (
    <nav className="crumbs" aria-label="今いる場所">
      {parts.slice(0, -1).map((p, i) => (
        <span key={i} className="crumb dir">
          {p}
          <span className="sep" aria-hidden="true">
            ›
          </span>
        </span>
      ))}
      <button className="crumb file linklike" onClick={() => onGo(1)} title={file}>
        {parts[parts.length - 1]}
      </button>
      {chain.map((d) => (
        <span key={d.id} className="crumb">
          <span className="sep" aria-hidden="true">
            ›
          </span>
          <button className={`linklike crumb-def ${d.kind}`} onClick={() => onGo(d.line)} title={`${d.id}（${d.line} 行）`}>
            <span className="sym" aria-hidden="true">
              {d.kind === "class" ? "C" : "ƒ"}
            </span>
            {d.name}
          </button>
        </span>
      ))}
    </nav>
  );
}

function innermost(o: Outline | undefined, n: number) {
  if (!o || !n) return undefined;
  const hits = o.defs.filter((d) => n >= d.line && n <= d.line_end);
  return hits.sort((a, b) => a.line_end - a.line - (b.line_end - b.line))[0];
}

type Def = Outline["defs"][number];

function FileDefs({ outline, onGo }: { outline?: Outline; onGo: (line: number) => void }) {
  if (!outline) return null;
  const ids = new Set(outline.defs.map((d) => d.id));
  const top = outline.defs.filter((d) => !d.parent || !ids.has(d.parent));
  return (
    <>
      <h3>このファイルの定義</h3>
      <p className="small muted">行を押すと、その行のある関数・クラスの中身を出します。クラスを開くと、メソッドが並びます。</p>
      <DefList defs={top} all={outline.defs} onGo={onGo} />
    </>
  );
}

// 子（メソッド・中の関数）は __init__ を先に、あとは行の順。子があるものは畳んで出す。
function DefList({ defs, all, onGo }: { defs: Def[]; all: Def[]; onGo: (line: number) => void }) {
  return (
    <ul className="plain def-list">
      {defs.map((d) => {
        const kids = all
          .filter((k) => k.parent === d.id)
          .sort((a, b) => Number(b.name === "__init__") - Number(a.name === "__init__") || a.line - b.line);
        const label = (
          <button className="linklike mono small" onClick={() => onGo(d.line)}>
            {d.kind === "class" ? "class " : d.id.startsWith("ts:") ? "関数 " : "def "}
            {d.name}
          </button>
        );
        if (kids.length === 0) return <li key={d.id}>{label}</li>;
        return (
          <li key={d.id}>
            <details>
              <summary className="small">
                {label}{" "}
                <span className="muted">
                  {d.kind === "class" ? "メソッド" : "中の関数"} {kids.length}
                </span>
              </summary>
              <DefList defs={kids} all={all} onGo={onGo} />
            </details>
          </li>
        );
      })}
    </ul>
  );
}

function ClassSide({ mapId, node, onGo }: { mapId: string; node: string; onGo: (line: number) => void }) {
  const s = useAsync(() => api.inside(mapId, node), [mapId, node]);
  return <Status s={s}>{(d) => (d.kind === "class" && !("missing" in d) ? <ClassInside d={d} onGo={onGo} /> : null)}</Status>;
}

function FunctionInsideOf({ mapId, node, file, onGo }: { mapId: string; node: string; file: string; onGo: Props["onGo"] }) {
  const s = useAsync(() => api.inside(mapId, node), [mapId, node]);
  if (!s.data || s.data.kind !== "function" || "missing" in s.data) return null;
  return <FunctionInside d={s.data} onGo={(l) => onGo(file, l)} />;
}

function Side({ mapId, node, onGo }: { mapId: string; node: string; onGo: Props["onGo"] }) {
  const s = useAsync(() => api.links(mapId, node), [mapId, node]);
  return (
    <Status s={s}>
      {(l) => (
        <>
          <span className="small muted">いる関数</span>
          <h3 className="mono">{l.node.name}</h3>
          <span className="mono small muted wrap">{l.node.id}</span>
          <FunctionInsideOf mapId={mapId} node={node} file={l.node.file} onGo={onGo} />
          <section>
            <h4>呼ぶ元 {l.callers.length}</h4>
            <ChangeImpact key={node} mapId={mapId} target={l.node} onGo={onGo} />
            {l.callers.length === 0 && <p className="small muted">このリポジトリの中に、この関数を呼ぶところはありません（入口か、外から呼ばれる）。</p>}
            <ul className="plain">
              {l.callers.map((c) => (
                <li key={`${c.src}:${c.line}`} className="caller-row">
                  <button className="linklike small" onClick={() => onGo(c.file, c.line)} title={`${c.file}:${c.line}`}>
                    <span className="mono">{c.name}</span> <span className="muted">{c.file.split("/").slice(-1)[0]}:{c.line}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h4>呼ぶ先（呼ぶ順）{l.callees.length}</h4>
            <ol className="callees ref-list">
              {l.callees.map((c, i) => (
                <Callee key={i} c={c} onGo={onGo} file={l.node.file} />
              ))}
            </ol>
          </section>
        </>
      )}
    </Status>
  );
}

function Callee({ c, onGo, file }: { c: CallRef; onGo: Props["onGo"]; file: string }) {
  const full = c.dst ?? c.target ?? c.raw ?? "?";
  const name = full.split(".").slice(-2).join(".");
  const ext = c.status === "external";
  return (
    <li className={`ref-row${ext ? " ext" : ""}`}>
      <button className="ref-line" onClick={() => onGo(file, c.line)} title={`${c.line} 行目で呼ぶ（押すとその行へ）`}>
        {c.line}
      </button>
      <span className="ref-main">
        {c.dst_file ? (
          <button className="ref-name linklike mono" onClick={() => onGo(c.dst_file!, c.dst_line ?? 1)} title={full}>
            {name}
          </button>
        ) : (
          <span className="ref-name mono" title={full}>
            {name}
          </span>
        )}
        {ext ? (
          <span className="ref-tag" title={`外のライブラリ（${full}）`}>
            外
          </span>
        ) : (
          c.status !== "resolved" && <span className={`mark ${c.status}`}>{STATUS[c.status] ?? c.status}</span>
        )}
      </span>
    </li>
  );
}

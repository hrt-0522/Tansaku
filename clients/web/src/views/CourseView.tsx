import { AiDot } from "../components/AiDot";
// ロードマップ（Issue #146、ADR 0049、docs/design/course.md）：リポジトリごとの章立ての教科書。
// 章とステップはサーバーのプログラムが決める（GET /course・/course/{chapter}）。AI の説明には印を付ける。
// 目次 → 章ごとのページ。機能の章は、入口から呼ばれる順に 1 ステップずつ、コードと説明を並べる。
import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { api, type ChapterHead, type Course, type CourseChapter, type CourseCheck, type CourseStep } from "../api";
import { AiNote, InsightsBar, useInsights } from "../components/InsightsBar";
import { Loc } from "../components/Loc";
import { rich } from "../components/Prose";
import { SourceView } from "../components/SourceView";
import { Splitter, usePaneWidth } from "../components/Splitter";
import { Term } from "../components/Term";
import type { ViewId } from "../route";
import { useProgress } from "../useProgress";
import { Status, useAsync } from "../useAsync";

type Props = {
  mapId: string;
  chapter?: string;
  onChapter: (id: string | undefined) => void;
  onOpen: (view: ViewId, entry?: string) => void;
};

// 「理解した」と言えること（ADR 0049）。教科書はこの順に章を並べる
const GOALS = [
  ["目的", "何のためのプロダクトで、主な機能は何かを言える", "第 0 章"],
  ["構造", "層と主な部品、それぞれの受け持ち、使う向きを言える", "第 1 章"],
  ["データ", "大事なデータがどこで作られ、使われるかを言える", "第 2 章"],
  ["振る舞い", "各機能について、入口から何が・どの順で呼ばれ、どこで分かれ、何を返すかを言える", "機能ごとの章"],
  ["変更の見当", "ここを変えると、どの機能に響くかを言える", "全部の章を読んだあと"],
] as const;

const KIND_LEAD: Record<string, string> = {
  intro: "このリポジトリが何のためのもので、どんな機能があるかを見ます。機能ごとに、あとの章で 1 つずつ中を読みます。",
  architecture: "モジュールを層ごとに並べています。上の層が下の層を使うのがふつうの向きです。",
  data: "機能の章で使うクラスから、データを持つものを優先して選びました。先に名前と置き場所を知っておくと、機能の章が読みやすくなります。",
  shared: "多くの機能から呼ばれる、末端の部品です。中を開かずに、名前と働きだけ覚えておけば先へ進めます。",
  gaps: "行き先がはっきりしない呼び出しです。ここは自分でソースを見て確かめます。",
};

function chapterNo(c: ChapterHead): string {
  if (c.kind === "shared" || c.kind === "gaps") return "付録";
  return `第 ${c.order} 章`;
}

export function CourseView({ mapId, chapter, onChapter, onOpen }: Props) {
  const insights = useInsights(mapId);
  const scope = JSON.stringify(insights.data?.scripts?.excluded ?? []);
  const course = useAsync(() => api.course(mapId), [mapId, scope]);
  const [read, setRead] = useProgress<string[]>(mapId, "course.read", `tansaku:course:${mapId}`, []);
  return (
    <Status s={course}>
      {(c) =>
        chapter ? (
          <ChapterPage
            mapId={mapId}
            course={c}
            id={chapter}
            read={read.includes(chapter)}
            onRead={(done) => {
              setRead((prev) => (done ? [...new Set([...prev, chapter])] : prev.filter((x) => x !== chapter)));
              if (done) {
                const next = c.chapters.find((x) => x.order === (c.chapters.find((y) => y.id === chapter)?.order ?? -1) + 1);
                onChapter(next?.id);
              }
            }}
            onChapter={onChapter}
            onOpen={onOpen}
          />
        ) : (
          <div className="read-page">
            <div className="view-head">
              <h1>ロードマップ</h1>
              <p className="read-lead">
                このリポジトリの教科書です。上の章から順にたどると、コードの一挙手一投足が分かります。
              </p>
            </div>
            <InsightsBar mapId={mapId} state={insights} onSettings={() => onOpen("settings")} />
            <Goals course={c} read={c.chapters.filter(ch => read.includes(ch.id)).length} />
            <Toc course={c} read={read} onChapter={onChapter} />
          </div>
        )
      }
    </Status>
  );
}

function Goals({ course, read }: { course: Course; read: number }) {
  return (
    <section className="read-sec">
      <h2>たどり終えたら、言えるようになること</h2>
      <ol className="course-goals">
        {GOALS.map(([k, v, where]) => (
          <li key={k}>
            <strong>{k}</strong>：{v}
            <span className="small muted">（{where}）</span>
          </li>
        ))}
      </ol>
      <p className="small">
        <span className="pill prog">抜けなし</span> 入口から届く関数 {course.reachable} のうち {course.explained} を、どこかの章で必ず 1 回説明します。
        {course.unexplained.length > 0 && <span className="pill warn">説明していない関数 {course.unexplained.length}</span>}
        {" "}読み終えた章 {read} / {course.chapters.length}
      </p>
    </section>
  );
}

function ChapterButton({ c, read, onChapter }: { c: ChapterHead; read: boolean; onChapter: (id: string) => void }) {
  return (
    <li>
      <button className={`course-ch${read ? " done" : ""}`} onClick={() => onChapter(c.id)}>
        <span className="small muted">{chapterNo(c)}</span>
        <span className={c.kind === "feature" ? "mono" : undefined}>{c.title}</span>
        {c.kind === "feature" && (
          <span className="small muted">
            {c.steps} ステップ・新しく読む関数 {c.metrics.new ?? 0}
          </span>
        )}
        {read && <span className="pill prog">読んだ</span>}
      </button>
    </li>
  );
}

function Toc({ course, read, onChapter }: { course: Course; read: string[]; onChapter: (id: string) => void }) {
  const by = useMemo(() => new Map(course.chapters.map((c) => [c.id, c])), [course]);
  const head = course.chapters.filter((c) => ["intro", "architecture", "data"].includes(c.kind));
  const tail = course.chapters.filter((c) => c.kind === "shared" || c.kind === "gaps");
  return (
    <>
      <section className="read-sec">
        <h2>まず全体を知る</h2>
        <ul className="course-toc">
          {head.map((c) => (
            <ChapterButton key={c.id} c={c} read={read.includes(c.id)} onChapter={onChapter} />
          ))}
        </ul>
      </section>
      <section className="read-sec">
        <h2>機能ごとに、入口から読む</h2>
        <p className="small muted">
          短い章から並べています。前の章で読んだ関数は、あとの章では「説明済み」になるので、後ろほど短くなります。
        </p>
        {course.parts
          .filter((p) => p.chapters.length > 0)
          .map((p) => (
            <div key={p.id} className="course-part">
              <h3>
                {p.name} {p.named_by === "llm" && <AiDot />} {p.previous && <span className="pill warn">以前の解説</span>}
              </h3>
              {p.summary && <p className="small">{rich(p.summary)}</p>}
              <ul className="course-toc">
                {p.chapters.map((id) => {
                  const c = by.get(id);
                  return c ? <ChapterButton key={id} c={c} read={read.includes(id)} onChapter={onChapter} /> : null;
                })}
              </ul>
              {p.same_shape.length > 0 && (
                <p className="small muted" title={p.same_shape.join("\n")}>
                  同じ形の入口 {p.same_shape.length}（前の章で読んだ関数だけで動くので、章はありません）
                </p>
              )}
            </div>
          ))}
      </section>
      <section className="read-sec">
        <h2>付録</h2>
        <ul className="course-toc">
          {tail.map((c) => (
            <ChapterButton key={c.id} c={c} read={read.includes(c.id)} onChapter={onChapter} />
          ))}
        </ul>
      </section>
    </>
  );
}

type PageProps = {
  mapId: string;
  course: Course;
  id: string;
  read: boolean;
  onRead: (done: boolean) => void;
  onChapter: (id: string | undefined) => void;
  onOpen: (view: ViewId, entry?: string) => void;
};

function ChapterPage({ mapId, course, id, read, onRead, onChapter, onOpen }: PageProps) {
  const ch = useAsync(() => api.chapter(mapId, id), [mapId, id]);
  const head = course.chapters.find((c) => c.id === id);
  const prev = head && course.chapters.find((c) => c.order === head.order - 1);
  const next = head && course.chapters.find((c) => c.order === head.order + 1);
  const part = head?.part ? course.parts.find((p) => p.id === head.part) : undefined;
  const no = (cid: string | null) => {
    const c = course.chapters.find((x) => x.id === cid);
    return c ? `${chapterNo(c)}${c.kind === "shared" || c.kind === "gaps" ? `：${c.title.replace("付録：", "")}` : ""}` : cid ?? "";
  };
  return (
    <div className="read-page course-page">
      <nav className="crumbs" aria-label="今いる場所">
        <button className="linklike" onClick={() => onChapter(undefined)}>
          ロードマップ
        </button>
        {part && (
          <span className="crumb">
            <span className="sep">›</span>
            {part.name}
          </span>
        )}
        {head && (
          <span className="crumb">
            <span className="sep">›</span>
            {chapterNo(head)}
          </span>
        )}
      </nav>
      <div className="view-head">
        <h1 className={head?.kind === "feature" ? "mono" : undefined}>
          {head ? `${chapterNo(head)}　${head.title}` : id}
        </h1>
        {head && KIND_LEAD[head.kind] && <p className="read-lead">{KIND_LEAD[head.kind]}</p>}
      </div>
      <Status s={ch}>
        {(c) => (
          <>
            {c.ai?.previous && <p className="small"><span className="pill warn">以前の解説</span> この章の解説は以前の指示で作成されました。</p>}
            <AiTop chapter={c} onChapter={onChapter} />
            {c.kind === "feature" ? (
              <Walk mapId={mapId} chapter={c} no={no} onChapter={onChapter} />
            ) : (
              <Items chapter={c} course={course} no={no} onChapter={onChapter} onOpen={onOpen} />
            )}
            <AiBottom chapter={c} />
            {c.checks && c.checks.length > 0 && <Checks key={c.id} checks={c.checks} />}
          </>
        )}
      </Status>
      <div className="course-foot">
        {prev ? (
          <button onClick={() => onChapter(prev.id)}>← {chapterNo(prev)}</button>
        ) : (
          <span />
        )}
        <button className={read ? undefined : "primary"} aria-pressed={read} onClick={() => onRead(!read)}>
          {read ? "読み終えた（取り消す）" : next ? "読み終えた → 次の章へ" : "読み終えた"}
        </button>
        {next ? <button onClick={() => onChapter(next.id)}>{chapterNo(next)} →</button> : <span />}
      </div>
    </div>
  );
}

function Walk({
  mapId,
  chapter,
  no,
  onChapter,
}: {
  mapId: string;
  chapter: CourseChapter;
  no: (id: string | null) => string;
  onChapter: (id: string | undefined) => void;
}) {
  const [pick, setPick] = useState<number>(1);
  useEffect(() => setPick(1), [chapter.id]);
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // ページを読み進めると、読む線の上にあるステップのコードを出す（Issue #212）
    const ol = list.current;
    if (!ol) return undefined;
    let scroller: HTMLElement | null = ol.parentElement;
    while (scroller && !/(auto|scroll)/.test(getComputedStyle(scroller).overflowY)) scroller = scroller.parentElement;
    const target: HTMLElement | Window = scroller ?? window;
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const code = ol.parentElement?.querySelector<HTMLElement>(".walk-code");
        const stacked = code ? getComputedStyle(code).order === "-1" : false;
        const view = scroller ? scroller.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
        const line = readingLine(view, stacked && code ? code.getBoundingClientRect().bottom : null);
        const cards = Array.from(ol.querySelectorAll<HTMLElement>(":scope > li[data-order]")).map((li) => {
          const r = li.getBoundingClientRect();
          return { order: Number(li.dataset.order), top: r.top, bottom: r.bottom };
        });
        const got = stepAt(cards, line);
        if (got !== null) setPick(got);
      });
    };
    target.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      target.removeEventListener("scroll", onScroll);
    };
  }, [chapter.id]);
  const [w, setW] = usePaneWidth("course-walk", 520, 260, 900);
  const [codeH, setCodeH] = usePaneWidth("course-code-h", 360, 160, 900);
  const cur = chapter.steps.find((s) => s.order === pick) ?? chapter.steps[0];
  const name = (id: string) => id.split(".").slice(-1)[0];
  return (
    <>
      <p className="small muted">
        <Term k="entry" />から、呼ばれる順に 1 ステップずつ並べています。字下げしたステップは、すぐ上のステップの中で呼ばれる・使われる関数です。ステップを押すと、右にその関数のコードが出ます。
      </p>
      <div className="course-walk-box">
        <div className="course-walk">
        <ol className="walk" style={{ width: w }} ref={list}>
          {chapter.steps.map((s, i) => (
            <li
              key={s.order}
              data-order={s.order}
              className={`walk-step ${s.status}${s.order === cur?.order ? " current" : ""}`}
              style={{ "--depth": String(Math.min(s.depth, 8)) } as CSSProperties}
            >
              {rails(chapter.steps, i).map((k) => (
                <span key={k} className="walk-rail" style={{ "--level": String(k) } as CSSProperties} aria-hidden="true" />
              ))}
              {s.depth > 0 && (
                <span className="walk-elbow" style={{ "--level": String(Math.min(s.depth, 8) - 1) } as CSSProperties} aria-hidden="true" />
              )}
              <div className="walk-card">
                <button className="walk-head" onClick={() => setPick(s.order)} aria-pressed={s.order === cur?.order}>
                  <span className="walk-no">{s.order}</span>
                  <span className="mono">{name(s.node_id)}</span>
                  {s.kind === "class" && <span className="pill">クラス</span>}
                </button>
                {s.via && (
                  <div className="small muted walk-via">{viaText(chapter.steps, i, name)}</div>
                )}
                {s.branch && (
                  <div className="small walk-branch">
                    <span className="muted">呼ぶ条件：</span>
                    <code>{s.branch.label}</code>
                  </div>
                )}
                <StepBody s={s} no={no} onChapter={onChapter} />
              </div>
            </li>
          ))}
        </ol>
        <Splitter label="ステップとコードの幅" value={w} min={260} max={900} onChange={setW} />
        <div className="walk-code" style={{ "--code-h": `${codeH}px` } as CSSProperties}>
          {cur && cur.file && (
            <SourceView
              mapId={mapId}
              file={cur.file}
              focus={[cur.line, cur.line_end || cur.line]}
              title={`${cur.order}. ${name(cur.node_id)}`}
            />
          )}
          <Splitter label="コードの高さ" value={codeH} min={160} max={900} onChange={setCodeH} orientation="horizontal" />
        </div>
        </div>
      </div>
    </>
  );
}

/** 読む線：見えている範囲の上から 3 分の 1。コードが上に止まっているときは、その下の残りの 3 分の 1（Issue #214）。 */
export function readingLine(view: { top: number; bottom: number }, codeBottom: number | null): number {
  const top = codeBottom ?? view.top;
  return top + (view.bottom - top) / 3;
}

/**
 * 「ステップ N を見る」でどれだけ動かすか（Issue #235）。ステップの頭を、読む線の少し上に止める。
 * コードが上に止まる形では、線はコードの欄の下にあるので、見出しが欄に隠れない。
 */
export function jumpBy(view: { top: number; bottom: number }, codeHeight: number | null, cardTop: number): number {
  const line = readingLine(view, codeHeight === null ? null : view.top + codeHeight);
  return cardTop - (line - 16);
}

/** 読む線（画面の上からの位置）の上にある、いちばん下のステップ。どれも線より下なら最初のステップ（Issue #212）。 */
export function stepAt(cards: { order: number; top: number; bottom: number }[], line: number): number | null {
  if (cards.length === 0) return null;
  let got = cards[0].order;
  for (const c of cards) if (c.top <= line) got = c.order;
  return got;
}

/**
 * ステップ i を通る縦の線の段（Issue #202）。段 k の線は、段 k+1 の続きのステップが
 * 段 k 以下のステップより先に来るときだけ、i を通して下へ延ばす。
 */
export function rails(steps: CourseStep[], i: number): number[] {
  const d = Math.min(steps[i].depth, 8);
  const out: number[] = [];
  for (let k = 0; k < d; k++) {
    for (let j = i + 1; j < steps.length; j++) {
      const dj = Math.min(steps[j].depth, 8);
      if (dj <= k) break;
      if (dj === k + 1) {
        out.push(k);
        break;
      }
    }
  }
  return out;
}

/** 下げたステップが、どのステップの中にあるか（字下げの意味をその場で言う。Issue #200）。 */
function viaText(steps: CourseStep[], i: number, name: (id: string) => string): string {
  const s = steps[i];
  let parent: CourseStep | undefined;
  for (let j = i - 1; j >= 0; j--) {
    if (steps[j].node_id === s.via && steps[j].depth === s.depth - 1) {
      parent = steps[j];
      break;
    }
  }
  const who = parent ? `${parent.order} の ${name(parent.node_id)}` : name(s.via ?? "");
  return s.edge === "calls" || !s.edge ? `${who} から呼ばれる` : `${who} の中で使う`;
}

const EXIT_WHAT: Record<string, string> = { raise: "例外で出る", yield: "値を渡す", return: "返す" };

/** 分かれ道と出口を、元のコードの行の順に 1 つの一覧にする（Issue #200）。 */
export function outline(s: CourseStep): { line: number; kind: string; depth: number; what: string; text: string }[] {
  const rows = [
    ...(s.blocks ?? []).map((b) => ({ line: b.line, kind: b.kind, depth: b.depth, what: "分かれ道", text: b.label })),
    ...(s.exits ?? []).map((x) => ({ line: x.line, kind: x.kind, depth: x.depth ?? 0, what: EXIT_WHAT[x.kind] ?? "返す", text: x.text })),
  ];
  return rows.sort((a, b) => a.line - b.line || a.depth - b.depth);
}

function StepBody({ s, no, onChapter }: { s: CourseStep; no: (id: string | null) => string; onChapter: (id: string | undefined) => void }) {
  if (s.status === "repeat") return <p className="small muted">前のステップに戻る呼び出しです。</p>;
  const explanation = s.ai && (
    <div className="walk-ai">
      <p className="walk-text">
        <AiDot /> {rich(s.ai.what ?? s.ai.recap)}
      </p>
      {s.ai.why && (
        <p className="walk-text">
          <strong className="small">なぜこう書くか</strong> {rich(s.ai.why)}
        </p>
      )}
      {s.ai.tip && (
        <p className="walk-tip small">
          <strong>初めての人へ</strong> {rich(s.ai.tip)}
        </p>
      )}
    </div>
  );
  if (s.status === "shared" || s.status === "explained") {
    const shared = s.status === "shared";
    return (
      <div className="walk-recap">
        {explanation}
        <button className="linklike small" onClick={() => onChapter(shared ? "shared" : s.ref ?? undefined)}>
          {shared ? `共通の部品：${no("shared")}で説明` : `${no(s.ref)}で説明済み`}
        </button>
      </div>
    );
  }
  return (
    <div className="walk-body">
      {explanation}
      {((s.blocks?.length ?? 0) > 0 || (s.exits?.length ?? 0) > 0) && (
        <ul className="walk-outline small" aria-label="分かれ道と出口">
          {outline(s).map((r) => (
            <li key={`${r.line}-${r.kind}`} style={{ "--depth": String(Math.min(r.depth, 8)) } as CSSProperties}>
              <span className="outline-no muted">{r.line}</span>
              <span className="outline-body">
                <span className={`outline-kind ${r.what === "分かれ道" ? "branch" : r.kind}`}>{r.what}</span>
                <code>{r.text}</code>
              </span>
            </li>
          ))}
        </ul>
      )}
      {s.outside.length > 0 && <Outside items={s.outside} />}
      <span className="small walk-open">
        <span className="muted">コードを開く：</span>
        <Loc file={s.file} line={s.line} />
      </span>
    </div>
  );
}

/** ライブラリなど外の呼び出し。同じ名前は 1 つにまとめ、たたんでおく（Issue #202）。 */
function Outside({ items }: { items: CourseStep["outside"] }) {
  const names = [...new Set(items.map((o) => o.raw))];
  const unresolved = new Set(items.filter((o) => o.status === "unresolved").map((o) => o.raw));
  return (
    <details className="walk-outside small">
      <summary className="muted">このリポジトリの外の呼び出し（{names.length}）</summary>
      <span className="walk-outside-list">
        {names.map((n) => (
          <code key={n} className={unresolved.has(n) ? "warn" : undefined}>
            {n}
          </code>
        ))}
      </span>
    </details>
  );
}

function Items({
  chapter,
  course,
  no,
  onChapter,
  onOpen,
}: {
  chapter: CourseChapter;
  course: Course;
  no: (id: string | null) => string;
  onChapter: (id: string | undefined) => void;
  onOpen: (view: ViewId, entry?: string) => void;
}) {
  const names = new Map(course.parts.map((p) => [p.id, p]));
  if (chapter.kind === "intro")
    return (
      <ul className="course-items">
        {chapter.items.map((i) => {
          const p = names.get(i.node_id);
          return (
            <li key={i.node_id}>
              <strong>{p?.name ?? i.label}</strong> {p?.named_by === "llm" && <AiDot />} {p?.previous && <span className="pill warn">以前の解説</span>}
              {p?.summary && <p className="small">{rich(p.summary)}</p>}
              <p className="small muted">
                入口 {i.metrics.entries}・章 {i.metrics.chapters}
                {i.members.length > 0 && (
                  <>
                    {"　"}
                    <button className="linklike" onClick={() => onChapter(i.members[0])}>
                      {no(i.members[0])}から読む
                    </button>
                  </>
                )}
              </p>
            </li>
          );
        })}
      </ul>
    );
  if (chapter.kind === "architecture")
    return (
      <>
        <ul className="course-items">
          {chapter.items.map((i) => (
            <li key={i.node_id}>
              <strong>{i.label}</strong> <span className="small muted">モジュール {i.metrics.modules}</span>
              <p className="small mono wrap">{i.members.slice(0, 12).join("　")}{i.members.length > 12 ? `　ほか ${i.members.length - 12}` : ""}</p>
            </li>
          ))}
        </ul>
        <p className="small">
          逆向き・飛び越しの依存 {chapter.metrics.violations ?? 0} 本。{" "}
          <button className="linklike" onClick={() => onOpen("arch")}>
            図と矢印の中身を資料で見る
          </button>
        </p>
      </>
    );
  if (chapter.kind === "gaps")
    return (
      <>
        <p className="small">
          結べない呼び出し {chapter.metrics.unresolved ?? 0}・どの入口からも届かない関数 {chapter.metrics.unreachable ?? 0}。{" "}
          <button className="linklike" onClick={() => onOpen("gaps")}>
            理由つきの一覧を開く
          </button>
        </p>
        <ul className="course-items">
          {chapter.items.map((i) => (
            <li key={`${i.node_id}-${i.line}-${i.label}`}>
              <code>{i.label}</code> <span className="small muted">（{i.node_id}・{course.chapters.find((c) => c.order === i.metrics.chapter)?.title ?? ""}）</span>{" "}
              <Loc file={i.file} line={i.line} />
            </li>
          ))}
        </ul>
      </>
    );
  // data・shared：名前と場所と、出てくる章
  return (
    <ul className="course-items">
      {chapter.items.map((i) => (
        <li key={i.node_id}>
          <strong className="mono">{i.label}</strong> <Loc file={i.file} line={i.line} />
          <span className="small muted mono"> {i.node_id}</span>
          {i.members.length > 0 && (
            <p className="small">
              出てくる章：
              {i.members.slice(0, 8).map((m) => (
                <button key={m} className="linklike" onClick={() => onChapter(m)}>
                  {" "}
                  {no(m)}
                </button>
              ))}
              {i.members.length > 8 && ` ほか ${i.members.length - 8}`}
            </p>
          )}
        </li>
      ))}
      {chapter.items.length === 0 && <li className="small muted">ありません。</li>}
    </ul>
  );
}

// AI が書いた本文（章の頭）。機能の章は「はじめに」と「先に知っておくこと」、第 0〜2 章は本文そのもの
function AiTop({ chapter, onChapter }: { chapter: CourseChapter; onChapter: (id: string | undefined) => void }) {
  const ai = chapter.ai;
  if (!ai) return null;
  const u = ai.unverified;
  if (chapter.kind === "feature")
    return (
      <>
        {ai.intro && (
          <AiNote title="はじめに" unverified={u}>
            <p className="book">{rich(ai.intro)}</p>
            {ai.access && (
              <>
                <h3>使える人</h3>
                <p className="book">{rich(ai.access)}</p>
              </>
            )}
          </AiNote>
        )}
        {ai.prerequisites && ai.prerequisites.length > 0 && (
          <section className="read-sec">
            <h2>先に知っておくこと</h2>
            <dl className="book-terms">
              {ai.prerequisites.map((p) => (
                <div key={p.term}>
                  <dt>{p.term}</dt>
                  <dd>{rich(p.explain)}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}
      </>
    );
  if (chapter.kind === "intro")
    return (
      <>
        {ai.product && (
          <AiNote title="このプロダクトについて" unverified={u}>
            <h3>目的</h3>
            <p className="book">{ai.product.purpose}</p>
            <h3>解決する課題</h3>
            <p className="book">{ai.product.problem}</p>
            <h3>使う人</h3>
            <p className="book">{ai.product.users}</p>
          </AiNote>
        )}
        {ai.use_cases && ai.use_cases.length > 0 && (
          <section className="read-sec">
            <h2>主な使い方</h2>
            <ol className="book-cases">
              {ai.use_cases.map((c) => (
                <li key={c.title}>
                  <strong>{c.title}</strong>
                  <p className="book">{rich(c.story)}</p>
                  {c.chapter && (
                    <button className="linklike small" onClick={() => onChapter(c.chapter ?? undefined)}>
                      この使い方の章を読む
                    </button>
                  )}
                </li>
              ))}
            </ol>
          </section>
        )}
        {ai.glossary && ai.glossary.length > 0 && (
          <section className="read-sec">
            <h2>用語集</h2>
            <dl className="book-terms">
              {ai.glossary.map((g) => (
                <div key={g.term}>
                  <dt>{g.term}</dt>
                  <dd>{rich(g.meaning)}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}
        {ai.stack && ai.stack.length > 0 && (
          <section className="read-sec">
            <h2>使っている技術</h2>
            <dl className="book-terms">
              {ai.stack.map((t) => (
                <div key={t.name}>
                  <dt>{t.name}</dt>
                  <dd>{rich(t.role)}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}
        <h2>機能の一覧</h2>
      </>
    );
  if (chapter.kind === "architecture" && ai.design)
    return (
      <AiNote title="設計の考え方" unverified={u}>
        <p className="book">{rich(ai.design.idea)}</p>
        <h3>1 つのリクエストの旅</h3>
        <p className="book">{rich(ai.design.journey)}</p>
        <h3>新しい機能を足すときは</h3>
        <p className="book">{rich(ai.design.where_to_add)}</p>
        {ai.design.cautions.length > 0 && (
          <>
            <h3>気を付ける所</h3>
            <ul>
              {ai.design.cautions.map((x) => (
                <li key={x}>{rich(x)}</li>
              ))}
            </ul>
          </>
        )}
      </AiNote>
    );
  if (chapter.kind === "data" && ai.data)
    return (
      <section className="read-sec">
        {ai.data.map((d) => (
          <AiNote key={d.class} title={d.class.split(".").slice(-1)[0]} unverified={[]}>
            <p className="small mono muted">{d.class}</p>
            <h3>何を表すか</h3>
            <p className="book">{rich(d.represents)}</p>
            <h3>主な項目</h3>
            <p className="book">{rich(d.fields)}</p>
            <h3>作られ方と保存のされ方</h3>
            <p className="book">{rich(d.lifecycle)}</p>
          </AiNote>
        ))}
        <h2>そのほかのクラス</h2>
      </section>
    );
  return null;
}

// 章の終わり（機能の章）：データの流れ・つまずきやすい所・自分で確かめる問い
function AiBottom({ chapter }: { chapter: CourseChapter }) {
  const ai = chapter.ai;
  if (!ai || chapter.kind !== "feature") return null;
  return (
    <>
      {ai.flow && (
        <AiNote title="データの流れのまとめ" unverified={[]}>
          <p className="book">{rich(ai.flow)}</p>
        </AiNote>
      )}
      {ai.pitfalls && ai.pitfalls.length > 0 && (
        <section className="read-sec">
          <h2>つまずきやすい所</h2>
          <ul>
            {ai.pitfalls.map((x) => (
              <li key={x}>{rich(x)}</li>
            ))}
          </ul>
        </section>
      )}
      {ai.questions && ai.questions.length > 0 && (
        <section className="read-sec">
          <h2>自分で確かめる</h2>
          {ai.questions.map((q) => (
            <details key={q.q} className="book-q">
              <summary>{rich(q.q)}</summary>
              <p>{rich(q.a)}</p>
            </details>
          ))}
        </section>
      )}
    </>
  );
}

// 章の終わりの確認の問題（Issue #224）。選んで答え合わせをするまで、正解は出さない
function Checks({ checks }: { checks: CourseCheck[] }) {
  const [done, setDone] = useState<Record<string, boolean>>({});
  const answered = Object.keys(done).length;
  const right = Object.values(done).filter(Boolean).length;
  return (
    <section className="read-sec checks">
      <h2>理解を確かめる</h2>
      <p className="checks-lead">
        <span>{checks.length} 問</span>
        {answered > 0 && <span className="checks-score">{`${answered} 問中 ${right} 問正解`}</span>}
      </p>
      {checks.map((q, i) => (
        <Check
          key={q.id}
          no={i + 1}
          q={q}
          onResult={(ok) =>
            setDone((d) => {
              const next = { ...d };
              if (ok === null) delete next[q.id];
              else next[q.id] = ok;
              return next;
            })
          }
        />
      ))}
    </section>
  );
}

const CODE_CHOICES = new Set(["uses", "branch", "exit", "order"]);

function Check({ no, q, onResult }: { no: number; q: CourseCheck; onResult: (ok: boolean | null) => void }) {
  const [picked, setPicked] = useState<number[]>([]);
  const [checked, setChecked] = useState(false);
  const correct = new Set(q.answer);
  const ok = picked.length === correct.size && picked.every((i) => correct.has(i));
  const pick = (i: number) => {
    if (checked) return;
    setPicked((p) => (q.multi ? (p.includes(i) ? p.filter((x) => x !== i) : [...p, i]) : [i]));
  };
  const show = () => {
    // ステップの頭を読む線の少し上に止めると、読み進めるときと同じ仕組みでそのステップが選ばれる
    const el = document.querySelector<HTMLElement>(`li[data-order="${q.step}"]`);
    if (!el) return;
    let scroller: HTMLElement | null = el.parentElement;
    while (scroller && !/(auto|scroll)/.test(getComputedStyle(scroller).overflowY)) scroller = scroller.parentElement;
    const view = scroller ? scroller.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
    const code = document.querySelector<HTMLElement>(".walk-code");
    const stacked = code ? getComputedStyle(code).order === "-1" : false;
    const by = jumpBy(view, stacked && code ? code.getBoundingClientRect().height : null, el.getBoundingClientRect().top);
    (scroller ?? window).scrollBy({ top: by, behavior: "smooth" });
  };
  const label = q.prompt.replace(/`/g, "");
  return (
    <fieldset className={`quiz-q${checked ? (ok ? " ok" : " ng") : ""}`} aria-label={label}>
      <legend>
        <span className="check-no">問 {no}</span>
        {rich(q.prompt)}
      </legend>
      <ul className="check-choices">
        {q.choices.map((c, i) => {
          const mark = checked ? (correct.has(i) ? " right" : picked.includes(i) ? " wrong" : "") : "";
          return (
            <li key={c} className={`check-choice${mark}`}>
              <label>
                <input
                  type={q.multi ? "checkbox" : "radio"}
                  name={q.id}
                  checked={picked.includes(i)}
                  disabled={checked}
                  onChange={() => pick(i)}
                />
                {CODE_CHOICES.has(q.kind) ? <code className="ic">{c}</code> : <span>{c}</span>}
                {mark === " right" && <span className="check-tag">正解</span>}
              </label>
            </li>
          );
        })}
      </ul>
      {checked ? (
        <div className="check-result">
          <p className="check-verdict">{ok ? "正解です。" : "正解は次のとおりです。"}</p>
          {!ok && (
            <ul className="check-answers">
              {q.answer.map((i) => (
                <li key={i}>{CODE_CHOICES.has(q.kind) ? <code className="ic">{q.choices[i]}</code> : q.choices[i]}</li>
              ))}
            </ul>
          )}
          <p>{rich(q.explain)}</p>
          <div className="check-actions">
            <button onClick={show}>{`ステップ ${q.step} を見る`}</button>
            <button
              className="linklike"
              onClick={() => {
                setPicked([]);
                setChecked(false);
                onResult(null);
              }}
            >
              やり直す
            </button>
          </div>
        </div>
      ) : (
        <div className="check-actions">
          <button
            className="primary"
            disabled={picked.length === 0}
            onClick={() => {
              setChecked(true);
              onResult(ok);
            }}
          >
            答え合わせ
          </button>
          {q.multi && <span className="check-hint">当てはまるものを全部選びます</span>}
        </div>
      )}
    </fieldset>
  );
}

import { AiDot } from "../components/AiDot";
// 読み方ガイド（Issue #97・#103）。コードを読む手順を 6 つのステップにし、段ごとに
// ねらい・やり方・気付くとよいこと・地図で分かることを出す（文は guideText.ts）。
// 問題モードでは同じステップで問いを出し、答えは予想を書くまで伏せる（予想 → 確かめる。docs/design/reading-practice.md）。
import { Children, createContext, useContext, useState, type ReactNode } from "react";
import { api, type Feature, type Folder, type Insights, type ModuleCard } from "../api";
import { Loc } from "../components/Loc";
import { SourceView } from "../components/SourceView";
import { EMPTY_STRUCTURE, StructureCheck, type Structure } from "../components/StructureCheck";
import type { ViewId, Zoom } from "../route";
import { STEPS } from "../guideText";
import { useProgress } from "../useProgress";
import { Splitter, usePaneWidth } from "../components/Splitter";
import { AiNote, InsightsBar, useInsights } from "../components/InsightsBar";
import { Status, useAsync } from "../useAsync";
import { FlowView } from "./FlowView";
import { IoView } from "./IoView";

type Stop = { file: string; line: number };
type Saved = {
  step: number;
  answers: Record<string, string>;
  revealed: string[];
  module?: string;
  entry?: string;
  structure?: Structure;
  trail?: Record<string, Stop[]>; // 入口ごとの、たどった道（ソースを開いた場所の並び）
};

const DEFAULTS: Saved = { step: 1, answers: {}, revealed: [] };


const LAYER: Record<string, string> = {
  api: "API（受け口）",
  deps: "依存の注入",
  service: "処理",
  model: "モデル",
  infra: "基盤",
  migration: "DB の移行",
  test: "テスト",
  unclassified: "まだ分けていない",
};
const layerName = (id: string | null) => (id ? LAYER[id] ?? id : "");

const QuizMode = createContext(false);

// 段の説明（左）と材料（右）。間の仕切りで幅を変えられる（Issue #121）。どの段でも同じ幅を使う
function GuideGrid({ children }: { children: ReactNode }) {
  const [w, setW] = usePaneWidth("guide-side", 380, 260, 720);
  const [first, ...rest] = Children.toArray(children);
  return (
    <div className="guide-grid" style={{ gridTemplateColumns: `min(${w}px, 65%) 6px minmax(0, 1fr)` }}>
      {first}
      <Splitter label="ステップの説明の幅" value={w} min={260} max={720} onChange={setW} />
      {rest}
    </div>
  );
}
// 裏で作った AI の解説（Issue #117）。問題モードでは渡さない（答えを先に言わせない）。
const InsightsCtx = createContext<Insights | undefined>(undefined);

type Props = { mapId: string; quiz?: boolean; onOpen: (view: ViewId, entry?: string) => void };

export function GuideView({ mapId, quiz = false, onOpen }: Props) {
  // 記録はサーバーに残す（Issue #115。鍵 guide）。前のブラウザの記録は一度だけ移す。
  const [raw, setRaw, saveError] = useProgress<Partial<Saved>>(mapId, "guide", `tansaku:guide:${mapId}`, DEFAULTS);
  const saved: Saved = { ...DEFAULTS, ...raw };
  const save = (patch: Partial<Saved>) => setRaw((prev) => ({ ...DEFAULTS, ...prev, ...patch }));
  const answer = (id: string, text: string) => save({ answers: { ...saved.answers, [id]: text } });
  const reveal = (id: string) => save({ revealed: [...new Set([...saved.revealed, id])] });
  const answered = Object.values(saved.answers).filter((t) => t.trim()).length;
  const ask = (id: string) => ({
    id,
    text: saved.answers[id] ?? "",
    revealed: saved.revealed.includes(id),
    onText: (t: string) => answer(id, t),
    onReveal: () => reveal(id),
  });
  const insights = useInsights(mapId, !quiz);
  const step = STEPS.find((s) => s.n === saved.step) ?? STEPS[0];
  const go = (n: number) => save({ step: n });

  return (
    <QuizMode.Provider value={quiz}>
    <InsightsCtx.Provider value={quiz ? undefined : insights.data}>
    <div className="guide">
      <div className="view-head">
        <h1>{quiz ? "問題モード" : "ロードマップ"}</h1>
        {saveError && <p className="error small">{saveError}</p>}
        {quiz ? (
          <p className="muted">
            コードを読む 6 つのステップで、問いに答えます。先に自分の予想を書き、そのあと答えを開いて比べます。
            自分で考えてから確かめると、ただ読むよりも覚えやすくなります。急ぐときは「予想を飛ばして見る」で答えを開けます。
          </p>
        ) : (
          <p className="muted">
            コードを読む手順を 6 つのステップにしました。上のステップから順に進めると、初めてのリポジトリでも、全体の形から 1 つの機能の中身まで読めるようになっています。
            ステップごとに「このステップのねらい」「やり方」「気付くとよいこと」と、このリポジトリで分かることを並べています。問題を解きたいときは、左の「問題モード」から同じステップで解けます。
          </p>
        )}
      </div>
      {!quiz && <InsightsBar mapId={mapId} state={insights} onSettings={() => onOpen("settings")} />}
      <div className="steps-bar">
        <ol className="steps" aria-label="ステップ">
          {STEPS.map((s) => (
            <li key={s.n}>
              <button aria-current={s.n === step.n ? "step" : undefined} onClick={() => go(s.n)}>
                <span className="step-n">{s.n}</span> {s.short}
              </button>
            </li>
          ))}
        </ol>
        {quiz && <span className="small muted">答えた問い {answered}</span>}
      </div>
      {step.n === 1 && (
        <Step1
          mapId={mapId}
          ask={ask("arch")}
          structure={saved.structure ?? EMPTY_STRUCTURE}
          onStructure={(structure) => save({ structure })}
          next={() => go(2)}
        />
      )}
      {step.n === 2 && (
        <Step2 mapId={mapId} module={saved.module} onModule={(module) => save({ module })} ask={ask} next={() => go(3)} />
      )}
      {step.n === 3 && (
        <Step3 mapId={mapId} entry={saved.entry} onEntry={(entry) => save({ entry })} ask={ask} next={() => go(4)} />
      )}
      {step.n === 4 && (
        <Step4
          mapId={mapId}
          quiz={quiz}
          entry={saved.entry}
          ask={ask}
          trail={(saved.entry && saved.trail?.[saved.entry]) || []}
          onStop={(stop) => {
            if (!saved.entry) return;
            const prev = saved.trail?.[saved.entry] ?? [];
            if (prev.some((x) => x.file === stop.file && x.line === stop.line)) return;
            save({ trail: { ...saved.trail, [saved.entry]: [...prev, stop] } });
          }}
          back={() => go(3)}
          next={() => go(5)}
        />
      )}
      {step.n === 5 && <Step5 mapId={mapId} quiz={quiz} entry={saved.entry} ask={ask} back={() => go(3)} next={() => go(6)} onOpen={onOpen} />}
      {step.n === 6 && <Step6 mapId={mapId} ask={ask} again={() => go(3)} />}
    </div>
    </InsightsCtx.Provider>
    </QuizMode.Provider>
  );
}

type Ask = { id: string; text: string; revealed: boolean; onText: (t: string) => void; onReveal: () => void };

// 段の左。ガイドでは、ねらい・やり方・気付くとよいこと・地図で分かることを初めから出す。
// 問題モードでは、問いを出し、地図の答えは予想を書くまで伏せる（予想 → 確かめる）。
function Side(p: { n: number; ask?: Ask; facts?: ReactNode; next?: ReactNode }) {
  const quiz = useContext(QuizMode);
  const t = STEPS[p.n - 1];
  return (
    <aside className="guide-side card">
      <span className="small muted">ステップ {p.n}</span>
      <h2>{t.title}</h2>
      {quiz ? (
        p.ask ? (
          <Question ask={p.ask} question={t.question} answer={p.facts} />
        ) : (
          <p className="small muted">右で選ぶと、問いが出ます。</p>
        )
      ) : (
        <>
          <div className="purpose">
            {t.purpose.map((x) => (
              <p key={x}>{x}</p>
            ))}
          </div>
          <div>
            <h3>やり方</h3>
            <ol className="howto">
              {t.howto.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ol>
          </div>
          <div>
            <h3>気付くとよいこと</h3>
            <ul className="notice-list">
              {t.notice.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </div>
          <details className="basis">
            <summary>このステップの根拠（研究）</summary>
            <ul className="small">
              {t.basis.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </details>
          {p.facts && (
            <div className="facts">
              <span className="pill prog">このリポジトリで分かること</span>
              {p.facts}
            </div>
          )}
        </>
      )}
      {p.next && (
        <div>
          <h3>次にやること</h3>
          {p.next}
        </div>
      )}
    </aside>
  );
}

function Question({ ask, question, answer }: { ask: Ask; question: string; answer?: ReactNode }) {
  const id = `q-${ask.id}`;
  return (
    <div className="question">
      <h3>問い</h3>
      <p>{question}</p>
      <label htmlFor={id} className="small muted">
        あなたの予想（答えを見る前に書く）
      </label>
      <textarea id={id} rows={4} value={ask.text} onChange={(e) => ask.onText(e.target.value)} />
      {!ask.revealed ? (
        <div className="row">
          <button className="primary" disabled={!ask.text.trim()} onClick={ask.onReveal}>
            答えと比べる
          </button>
          <button className="linklike small" onClick={ask.onReveal}>
            予想を飛ばして見る
          </button>
        </div>
      ) : (
        <div className="answer-box">
          <span className="pill prog">答え</span>
          {answer}
          <p className="small muted">自分の予想と違うところは、どこで食い違ったかを予想の欄に書き足すと身に付きます。</p>
        </div>
      )}
    </div>
  );
}

// ステップ 1：フォルダの木
type Step1Props = { mapId: string; ask: Ask; structure: Structure; onStructure: (s: Structure) => void; next: () => void };

function Step1({ mapId, ask, structure, onStructure, next }: Step1Props) {
  const quiz = useContext(QuizMode);
  const tree = useAsync(() => api.tree(mapId), [mapId]);
  const [src, setSrc] = useState<{ file: string; focus: [number, number] }>();
  const layers = useAsync(() => api.layers(mapId), [mapId]);
  const ov = useContext(InsightsCtx)?.overview;
  const answer = (
    <>
    {ov && (
      <AiNote title="このリポジトリのあらまし" unverified={ov.unverified}>
        <p className="small">{ov.purpose}</p>
        <p className="small">
          <strong>読み方：</strong>
          {ov.how_to_read}
        </p>
        {ov.start_at.length > 0 && (
          <p className="small">
            <strong>始める場所：</strong>
            <span className="mono">{ov.start_at.join("、")}</span>
          </p>
        )}
      </AiNote>
    )}
    <Status s={layers}>
      {(v) => (
        <>
          <p className="small">モジュールの名前と入口から、次の層に分けました。右の木にも層を付けました。</p>
          <ul className="plain">
            {v.layers
              .filter((ly) => ly.modules.length > 0)
              .map((ly) => (
                <li key={ly.id} className="small">
                  <strong>{ly.title}</strong>（{ly.modules.length}）：{ly.role}
                </li>
              ))}
          </ul>
          <p className="small">
            層の向きに逆らう呼び出し：<strong>{v.violations.length}</strong> 本（「アーキテクチャと責務」で見られます）
          </p>
        </>
      )}
    </Status>
    </>
  );
  return (
    <GuideGrid>
      <Side
        n={1}
        ask={ask}
        facts={answer}
        next={
          <button className="secondary" onClick={next}>
            ステップ 2：モジュールの責務へ
          </button>
        }
      />
      <section className="guide-material">
        <h3>フォルダの木（本体だけ。テスト・見本・スパイクは外しています）</h3>
        <Status s={tree}>
          {(t) => (
            <>
              <FolderTree
                items={t.items}
                layers={!quiz || ask.revealed ? Object.fromEntries((layers.data?.layers ?? []).map((ly) => [ly.id, ly.title])) : undefined}
              />
              <details className="aside-box" open={quiz}>
                <summary>自分の推測と比べる（しなくても先へ進めます）</summary>
                <StructureCheck
                  mapId={mapId}
                  folders={t.items}
                  value={structure}
                  onChange={onStructure}
                  onSource={(file, line) => setSrc({ file, focus: [line, line] })}
                />
              </details>
            </>
          )}
        </Status>
        {src && <SourceView mapId={mapId} file={src.file} focus={src.focus} title="食い違い・合うつながりの場所" />}
      </section>
    </GuideGrid>
  );
}

const SHOW_DEPTH = 2;

// layers は答えを開いたあとだけ渡す（層の id → 名前）。分けられなかったフォルダには付けない
function FolderTree({ items, layers }: { items: Folder[]; layers?: Record<string, string> }) {
  const [open, setOpen] = useState<string[]>([]);
  const max = Math.max(1, ...items.map((f) => f.all_functions));
  // 深さ 0〜2 は初めから見せ、その下は開いたフォルダだけ
  const visible = items.filter((f) => {
    if (f.depth <= SHOW_DEPTH) return true;
    const parent = f.path.replace(/[^/]+\/$/, "");
    return open.includes(parent) && items.some((g) => g.path === parent);
  });
  const hasChildren = (f: Folder) => items.some((g) => g.depth === f.depth + 1 && g.path.startsWith(f.path));
  return (
    <ul className="tree">
      {visible.map((f) => {
        const name = f.path.split("/").slice(-2, -1)[0] || f.path;
        const canOpen = f.depth >= SHOW_DEPTH && hasChildren(f);
        const isOpen = open.includes(f.path);
        return (
          <li key={f.path}>
            <span className="tree-label" style={{ paddingLeft: f.depth * 18 }}>
            {canOpen ? (
              <button
                className="linklike tree-toggle"
                aria-expanded={isOpen}
                onClick={() => setOpen(isOpen ? open.filter((x) => x !== f.path) : [...open, f.path])}
              >
                {isOpen ? "▾" : "▸"}
              </button>
            ) : (
              <span className="tree-toggle" />
            )}
            <span className="mono tree-name" title={f.path}>
              {name}/
            </span>
            {layers && f.layer && f.layer !== "unclassified" && <span className="pill prog">{layers[f.layer] ?? f.layer}</span>}
            </span>
            <span className="tree-bar" aria-hidden="true">
              <span style={{ width: `${(f.all_functions / max) * 100}%` }} />
            </span>
            <span className="small muted nowrap tree-count">
              ファイル {f.all_files} · 関数 {f.all_functions}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

// ステップ 2：中核のモジュールの責務
function Step2(p: { mapId: string; module?: string; onModule: (m: string) => void; ask: (id: string) => Ask; next: () => void }) {
  const road = useAsync(() => api.roadmap(p.mapId), [p.mapId]);
  const core = road.data?.steps.find((s) => s.id === "core")?.items ?? [];
  const module = p.module && core.some((c) => c.node_id === p.module) ? p.module : core[0]?.node_id;
  const card = useAsync(() => (module ? api.module(p.mapId, module) : Promise.resolve(undefined)), [p.mapId, module]);
  const [focus, setFocus] = useState<[number, number]>();
  const ask = module ? p.ask(`resp:${module}`) : undefined;
  const insightMods = useContext(InsightsCtx)?.modules;
  const mi = module ? insightMods?.[module] : undefined;
  return (
    <GuideGrid>
      <Side
        n={2}
        ask={ask}
        facts={
          card.data && (
            <>
              {mi && (
                <AiNote title="このモジュールの役目" unverified={mi.unverified}>
                  <p className="small">
                    <strong>{mi.role}</strong>
                  </p>
                  <p className="small">{mi.detail}</p>
                </AiNote>
              )}
              <CardFacts card={card.data} />
            </>
          )
        }
        next={
          <>
            <p className="small">ほかのモジュールでも同じことをします。2〜3 個できたら次へ。</p>
            <button className="secondary" onClick={p.next}>
              ステップ 3：機能を選ぶへ
            </button>
          </>
        }
      />
      <section className="guide-material">
        <div className="chips" role="group" aria-label="モジュール">
          {road.loading && <span className="muted small">読み込み中…</span>}
          {core.map((c) => (
            <button key={c.node_id} className="chip mono" aria-pressed={c.node_id === module} onClick={() => (setFocus(undefined), p.onModule(c.node_id))}>
              {c.node_id.split(".").slice(-2).join(".")}
            </button>
          ))}
        </div>
        {card.data && (
          <div className="card">
            <div className="card-title">
              <h3 className="mono wrap">{card.data.id}</h3>
            </div>
            <p className="small muted">定義（名前が手がかり。押すとソースへ）</p>
            <ul className="defs">
              {card.data.defs.map((d) => (
                <li key={d.id}>
                  <button className="linklike mono" onClick={() => setFocus([d.line, d.line_end])}>
                    {d.kind === "class" ? "class " : "def "}
                    {d.name}
                  </button>
                  <span className="small muted">
                    {d.line} 行{d.methods ? ` · 中に ${d.methods}` : ""}
                    {d.callers ? ` · 外から ${d.callers} 回` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {card.data && <SourceView mapId={p.mapId} file={card.data.file} focus={focus} />}
      </section>
    </GuideGrid>
  );
}

function CardFacts({ card }: { card: ModuleCard }) {
  const mods = (xs: ModuleCard["uses"]) =>
    xs.length ? xs.slice(0, 6).map((x) => `${x.module.split(".").slice(-2).join(".")}（${layerName(x.layer)}）`).join("、") : "なし";
  return (
    <ul className="plain small">
      <li>
        層：<strong>{layerName(card.layer)}</strong>
      </li>
      <li>呼ぶ元（このモジュールを使う）：{mods(card.used_by)}</li>
      <li>呼ぶ先（このモジュールが使う）：{mods(card.uses)}</li>
      <li>外のライブラリ：{card.externals.length ? card.externals.slice(0, 6).map((x) => x.package).join("、") : "なし"}</li>
      <li>ここにある入口：{card.entries.length}</li>
    </ul>
  );
}

// ステップ 3：機能を選ぶ
function Step3(p: { mapId: string; entry?: string; onEntry: (e: string) => void; ask: (id: string) => Ask; next: () => void }) {
  const feats = useAsync(() => api.features(p.mapId), [p.mapId]);
  const fi = useContext(InsightsCtx)?.features ?? {};
  const main = (feats.data?.items ?? []).filter((f) => !f.aside).sort((a, b) => b.reach - a.reach);
  const chosen = main.find((f) => p.entry && f.entries.includes(p.entry));
  const ask = chosen ? p.ask(`feat:${chosen.id}`) : undefined;
  return (
    <GuideGrid>
      <Side
        n={3}
        ask={ask}
        facts={chosen && <FeatureFacts f={chosen} />}
        next={
          chosen ? (
            <button className="secondary" onClick={p.next}>
              ステップ 4：入口から追うへ
            </button>
          ) : (
            <p className="small muted">右で入口を 1 つ選ぶと進めます。</p>
          )
        }
      />
      <section className="guide-material">
        <Status s={feats}>
          {() => (
            <div className="table-box">
              <table aria-label="選べる機能">
                <thead>
                  <tr>
                    <th>機能</th>
                    <th className="num">届く関数</th>
                    <th>入口</th>
                  </tr>
                </thead>
                <tbody>
                  {main.slice(0, 20).map((f) => (
                    <tr key={f.id} className={chosen?.id === f.id ? "chosen" : undefined}>
                      <td>
                        <span className="feature-name">{f.name}</span>
                        {fi[f.id] && (
                          <span className="small block feature-ai">
                            <AiDot /> <strong>{fi[f.id].name}</strong>：{fi[f.id].summary}
                            {fi[f.id].unverified.length > 0 && <span className="muted">（確かめられなかった名前あり）</span>}
                          </span>
                        )}
                        <span className="mono small muted wrap block">{f.module}</span>
                      </td>
                      <td className="num">{f.reach}</td>
                      <td>
                        <ul className="plain">
                          {f.entries.slice(0, 4).map((e) => (
                            <li key={e}>
                              <button className="linklike mono small" aria-pressed={p.entry === e} onClick={() => p.onEntry(e)}>
                                {p.entry === e ? "✓ " : ""}
                                {e.slice(f.module.length + 1) || e}
                              </button>
                            </li>
                          ))}
                          {f.entries.length > 4 && <li className="small muted">ほか {f.entries.length - 4}（資料の「機能一覧」で）</li>}
                        </ul>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Status>
      </section>
    </GuideGrid>
  );
}

function FeatureFacts({ f }: { f: Feature }) {
  return (
    <ul className="plain small">
      <li>
        モジュール：<span className="mono">{f.module}</span>
      </li>
      <li>
        種類：{f.framework}・入口 {f.entries.length}
      </li>
      <li>
        入口から届く関数：<strong>{f.reach}</strong>（この機能を読み切るときに出会う関数の数）
      </li>
    </ul>
  );
}

function NeedEntry({ n, back }: { n: number; back: () => void }) {
  return (
    <div className="card">
      <h2>
        ステップ {n}：{STEPS[n - 1].title}
      </h2>
      <p>先にステップ 3 で機能（入口）を 1 つ選んでください。</p>
      <button className="secondary" onClick={back}>
        ステップ 3 へ
      </button>
    </div>
  );
}

// ステップ 4：入口から追う
type Step4Props = {
  mapId: string;
  quiz: boolean;
  entry?: string;
  ask: (id: string) => Ask;
  trail: Stop[];
  onStop: (s: Stop) => void;
  back: () => void;
  next: () => void;
};

function Step4(p: Step4Props) {
  const [zoom, setZoom] = useState<Zoom>(1);
  const [src, setSrc] = useState<{ file: string; focus: [number, number] }>();
  const head = useAsync(() => (p.entry ? api.flow(p.mapId, p.entry, { zoom: 1, depth: 0 }) : Promise.resolve(undefined)), [p.mapId, p.entry]);
  // 入口から届く関数（段 2 の流れの点）と、そのうちソースを開いたもの
  const full = useAsync(() => (p.entry ? api.flow(p.mapId, p.entry, { zoom: 2 }) : Promise.resolve(undefined)), [p.mapId, p.entry]);
  const funcs = Object.values(full.data?.nodes ?? {}).filter((n) => n.kind === "function");
  const seen = funcs.filter((n) => p.trail.some((t) => t.file === n.file && t.line >= n.line && t.line <= n.line_end));
  const open = (file: string, line: number) => {
    setSrc({ file, focus: [line, line] });
    p.onStop({ file, line });
  };
  if (!p.entry) return <NeedEntry n={4} back={p.back} />;
  const entryNode = head.data?.entry;
  const shown = src ?? (entryNode && { file: entryNode.file, focus: [entryNode.line, entryNode.line_end] as [number, number] });
  const ask = p.ask(`trace:${p.entry}`);
  const tree = (
    <div className="embedded">
      <p className="small">呼ばれる順の木です。場所を押すと、そのソースを出します。レベル 1 は層をまたぐところだけ、レベル 2 は全部です。</p>
      <FlowView mapId={p.mapId} entry={p.entry} zoom={zoom} onZoom={setZoom} onPick={() => {}} onSource={open} bare />
    </div>
  );
  return (
    <GuideGrid>
      <Side
        n={4}
        ask={ask}
        facts={p.quiz ? tree : undefined}
        next={
          <button className="secondary" onClick={p.next}>
            ステップ 5：入出力と依存へ
          </button>
        }
      />
      <section className="guide-material">
        <div className="chips">
          {entryNode && <Loc file={entryNode.file} line={entryNode.line} onOpen={() => setSrc(undefined)} />}
          {full.data && (
            <span className="pill">
              届く関数 {funcs.length} のうち {seen.length} を見た
            </span>
          )}
        </div>
        {!p.quiz && (
          <section className="card">
            <h3>呼ばれる順の木（このリポジトリで分かること）</h3>
            {tree}
          </section>
        )}
        {shown && <SourceView mapId={p.mapId} file={shown.file} focus={shown.focus} title={src ? "押した場所" : "入口"} />}
        {p.trail.length > 0 && (
          <section className="card trail">
            <h3>たどった道</h3>
            <ol className="small">
              {p.trail.map((t, i) => (
                <li key={i}>
                  <Loc file={t.file} line={t.line} onOpen={(file, line) => setSrc({ file, focus: [line, line] })} />
                </li>
              ))}
            </ol>
          </section>
        )}
      </section>
    </GuideGrid>
  );
}

// ステップ 5：入出力と依存
function Step5(p: {
  mapId: string;
  quiz: boolean;
  entry?: string;
  ask: (id: string) => Ask;
  back: () => void;
  next: () => void;
  onOpen: (v: ViewId, entry?: string) => void;
}) {
  const head = useAsync(() => (p.entry ? api.flow(p.mapId, p.entry, { zoom: 1, depth: 0 }) : Promise.resolve(undefined)), [p.mapId, p.entry]);
  if (!p.entry) return <NeedEntry n={5} back={p.back} />;
  const entryNode = head.data?.entry;
  const ask = p.ask(`io:${p.entry}`);
  const io = (
    <div className="embedded">
      <IoView mapId={p.mapId} entry={p.entry} onPick={() => {}} onFlow={(e) => p.onOpen("flow", e)} />
    </div>
  );
  return (
    <GuideGrid>
      <Side
        n={5}
        ask={ask}
        facts={p.quiz ? io : undefined}
        next={
          <button className="secondary" onClick={p.next}>
            ステップ 6：テストと見本で確かめるへ
          </button>
        }
      />
      <section className="guide-material">
        {!p.quiz && (
          <section className="card">
            <h3>受け取るもの・頼るもの（このリポジトリで分かること）</h3>
            {io}
          </section>
        )}
        {entryNode && <SourceView mapId={p.mapId} file={entryNode.file} focus={[entryNode.line, entryNode.line_end]} title="入口" />}
      </section>
    </GuideGrid>
  );
}

// ステップ 6：テストと見本で確かめる
function Step6(p: { mapId: string; ask: (id: string) => Ask; again: () => void }) {
  const road = useAsync(() => api.roadmap(p.mapId), [p.mapId]);
  const items = road.data?.steps.find((s) => s.id === "check")?.items ?? [];
  const [pick, setPick] = useState<string>();
  const it = items.find((x) => x.node_id === pick) ?? items[0];
  const ask = it ? p.ask(`test:${it.node_id}`) : undefined;
  return (
    <GuideGrid>
      <Side
        n={6}
        ask={ask}
        facts={
          it && (
            <ul className="plain small">
              <li>{it.label}</li>
              {it.target && (
                <li>
                  確かめている入口：<span className="mono wrap">{it.target}</span>
                </li>
              )}
            </ul>
          )
        }
        next={
          <>
            <p className="small">ここまでで 1 つの機能を読み切りました。ステップ 3 に戻って次の機能を選びます。</p>
            <button className="secondary" onClick={p.again}>
              ステップ 3 で次の機能を選ぶ
            </button>
          </>
        }
      />
      <section className="guide-material">
        {road.loading && <p className="muted small">読み込み中…</p>}
        {!road.loading && items.length === 0 && <p className="muted">代表の入口に届くテストや見本は、見つかりませんでした。</p>}
        <div className="chips" role="group" aria-label="テストと見本">
          {items.map((x) => (
            <button key={x.node_id} className="chip mono" aria-pressed={x.node_id === it?.node_id} onClick={() => setPick(x.node_id)}>
              {x.node_id.split(".").slice(-1)[0]}
            </button>
          ))}
        </div>
        {it && <SourceView mapId={p.mapId} file={it.file} focus={[it.line, it.line + 15]} title="テストか見本" />}
      </section>
    </GuideGrid>
  );
}

// 読み方ガイド（Issue #97）。コードを読む手順を 5 つの段にし、段ごとに
// 「やること・見るところ・自分の予想・地図の答え・次にやること」を出す。
// 答えは、予想を書くまで伏せる（予想 → 確かめる。docs/design/reading-practice.md）。
import { useState, type ReactNode } from "react";
import { api, type Feature, type Folder, type ModuleCard } from "../api";
import { Loc } from "../components/Loc";
import { SourceView } from "../components/SourceView";
import { EMPTY_STRUCTURE, StructureCheck, type Structure } from "../components/StructureCheck";
import type { ViewId, Zoom } from "../route";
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

const store = (mapId: string) => `tansaku:guide:${mapId}`;
const load = (mapId: string): Saved => ({
  step: 1,
  answers: {},
  revealed: [],
  ...JSON.parse(localStorage.getItem(store(mapId)) ?? "{}"),
});

const STEPS = [
  { n: 1, short: "構造", title: "構造からアーキテクチャを推測する" },
  { n: 2, short: "責務", title: "モジュールの責務を言葉にする" },
  { n: 3, short: "機能", title: "機能を 1 つ選ぶ" },
  { n: 4, short: "追う", title: "入口から処理を追う" },
  { n: 5, short: "入出力", title: "入出力と依存を確かめる" },
  { n: 6, short: "テスト", title: "テストと見本で確かめる" },
];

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

type Props = { mapId: string; onOpen: (view: ViewId, entry?: string) => void };

export function GuideView({ mapId, onOpen }: Props) {
  const [saved, setSaved] = useState<Saved>(() => load(mapId));
  const save = (patch: Partial<Saved>) => {
    setSaved((prev) => {
      const next = { ...prev, ...patch };
      localStorage.setItem(store(mapId), JSON.stringify(next));
      return next;
    });
  };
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
  const step = STEPS.find((s) => s.n === saved.step) ?? STEPS[0];
  const go = (n: number) => save({ step: n });

  return (
    <div className="guide">
      <div className="view-head">
        <h1>読み方ガイド</h1>
        <p className="muted">
          コードを読む手順を 6 つの段にしました。段ごとに、まず自分で予想を書き、そのあと地図（プログラムが決まった手順で作った事実）と比べます。
          予想を書くまで、地図の答えは伏せてあります。
        </p>
      </div>
      <div className="steps-bar">
        <ol className="steps" aria-label="段">
          {STEPS.map((s) => (
            <li key={s.n}>
              <button aria-current={s.n === step.n ? "step" : undefined} onClick={() => go(s.n)}>
                <span className="step-n">{s.n}</span> {s.short}
              </button>
            </li>
          ))}
        </ol>
        <span className="small muted">答えた問い {answered}</span>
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
      {step.n === 5 && <Step5 mapId={mapId} entry={saved.entry} ask={ask} back={() => go(3)} next={() => go(6)} onOpen={onOpen} />}
      {step.n === 6 && <Step6 mapId={mapId} ask={ask} again={() => go(3)} />}
    </div>
  );
}

type Ask = { id: string; text: string; revealed: boolean; onText: (t: string) => void; onReveal: () => void };

// 段の左：やること・見るところ・問い・地図の答え・次へ
function Side(p: { title: string; n: number; doing: ReactNode; look: ReactNode; ask?: Ask; question?: string; answer?: ReactNode; next?: ReactNode }) {
  return (
    <aside className="guide-side card">
      <span className="small muted">段 {p.n}</span>
      <h2>{p.title}</h2>
      <div>
        <h3>この段でやること</h3>
        {p.doing}
      </div>
      <div>
        <h3>見るところ</h3>
        {p.look}
      </div>
      {p.ask && p.question && <Question ask={p.ask} question={p.question} answer={p.answer} />}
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
        あなたの予想（地図を見る前に書く）
      </label>
      <textarea id={id} rows={4} value={ask.text} onChange={(e) => ask.onText(e.target.value)} />
      {!ask.revealed ? (
        <div className="row">
          <button className="primary" disabled={!ask.text.trim()} onClick={ask.onReveal}>
            地図の答えと比べる
          </button>
          <button className="linklike small" onClick={ask.onReveal}>
            予想を飛ばして見る
          </button>
        </div>
      ) : (
        <div className="answer-box">
          <span className="pill prog">地図の答え（プログラム）</span>
          {answer}
          <p className="small muted">自分の予想と違うところは、どこで食い違ったかを予想の欄に書き足すと身に付きます。</p>
        </div>
      )}
    </div>
  );
}

// 段 1：フォルダの木
type Step1Props = { mapId: string; ask: Ask; structure: Structure; onStructure: (s: Structure) => void; next: () => void };

function Step1({ mapId, ask, structure, onStructure, next }: Step1Props) {
  const tree = useAsync(() => api.tree(mapId), [mapId]);
  const [src, setSrc] = useState<{ file: string; focus: [number, number] }>();
  const layers = useAsync(() => api.layers(mapId), [mapId]);
  const answer = (
    <Status s={layers}>
      {(v) => (
        <>
          <p className="small">モジュールの名前と入口から、プログラムが次の層に分けました。右の木にも層を付けました。</p>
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
  );
  return (
    <div className="guide-grid">
      <Side
        n={1}
        title={STEPS[0].title}
        doing={<p>中のコードはまだ読まず、フォルダの名前と大きさだけで、全体の作りの見当を付けます。初めに地図を頭に作ると、あとで迷いにくくなります。</p>}
        look={<p>右の木。大きいフォルダ（関数が多い）から見ます。名前が役目を表していることが多いです（api・services・models・db など）。</p>}
        ask={ask}
        question="それぞれのフォルダは何の役目だと思いますか。どれがどれを使う向きになっていそうですか。"
        answer={answer}
        next={
          <button className="secondary" onClick={next}>
            段 2：モジュールの責務へ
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
                layers={ask.revealed ? Object.fromEntries((layers.data?.layers ?? []).map((ly) => [ly.id, ly.title])) : undefined}
              />
              <StructureCheck
                mapId={mapId}
                folders={t.items}
                value={structure}
                onChange={onStructure}
                onSource={(file, line) => setSrc({ file, focus: [line, line] })}
              />
            </>
          )}
        </Status>
        {src && <SourceView mapId={mapId} file={src.file} focus={src.focus} title="食い違い・合うつながりの場所" />}
      </section>
    </div>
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
          <li key={f.path} style={{ paddingLeft: f.depth * 20 }}>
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
            <span className="tree-bar" aria-hidden="true">
              <span style={{ width: `${(f.all_functions / max) * 100}%` }} />
            </span>
            <span className="small muted nowrap">
              ファイル {f.all_files} · 関数 {f.all_functions}
            </span>
            {layers && f.layer && f.layer !== "unclassified" && <span className="pill prog">{layers[f.layer] ?? f.layer}</span>}
          </li>
        );
      })}
    </ul>
  );
}

// 段 2：中核のモジュールの責務
function Step2(p: { mapId: string; module?: string; onModule: (m: string) => void; ask: (id: string) => Ask; next: () => void }) {
  const road = useAsync(() => api.roadmap(p.mapId), [p.mapId]);
  const core = road.data?.steps.find((s) => s.id === "core")?.items ?? [];
  const module = p.module && core.some((c) => c.node_id === p.module) ? p.module : core[0]?.node_id;
  const card = useAsync(() => (module ? api.module(p.mapId, module) : Promise.resolve(undefined)), [p.mapId, module]);
  const [focus, setFocus] = useState<[number, number]>();
  const ask = module ? p.ask(`resp:${module}`) : undefined;
  return (
    <div className="guide-grid">
      <Side
        n={2}
        title={STEPS[1].title}
        doing={
          <p>
            多くの機能が通る中核のモジュールを 1 つずつ取り上げ、「何を受け持つか」を一文にします。本文を全部読む前に、定義の名前の並びから当てます。
          </p>
        }
        look={
          <>
            <p>右の上で、モジュールを選びます（プログラムが、届く入口の多い順に選びました）。</p>
            <p>定義の名前を押すと、ソースのその場所が光ります。名前・引数・最初の数行だけを見ます。</p>
          </>
        }
        ask={ask}
        question="このモジュールの責務を一文で書いてください。"
        answer={card.data && <CardFacts card={card.data} />}
        next={
          <>
            <p className="small">ほかのモジュールでも同じことをします。2〜3 個できたら次へ。</p>
            <button className="secondary" onClick={p.next}>
              段 3：機能を選ぶへ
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
    </div>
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

// 段 3：機能を選ぶ
function Step3(p: { mapId: string; entry?: string; onEntry: (e: string) => void; ask: (id: string) => Ask; next: () => void }) {
  const feats = useAsync(() => api.features(p.mapId), [p.mapId]);
  const main = (feats.data?.items ?? []).filter((f) => !f.aside).sort((a, b) => b.reach - a.reach);
  const chosen = main.find((f) => p.entry && f.entries.includes(p.entry));
  const ask = chosen ? p.ask(`feat:${chosen.id}`) : undefined;
  return (
    <div className="guide-grid">
      <Side
        n={3}
        title={STEPS[2].title}
        doing={<p>全部を読もうとせず、1 つの機能に絞ります。中くらいの大きさ（届く関数が数十）の機能が始めやすいです。</p>}
        look={<p>右の表。名前と入口（URL やコマンド）から、自分が分かりそうなものを選びます。</p>}
        ask={ask}
        question="名前と入口だけで、この機能が何をするか予想してください。"
        answer={chosen && <FeatureFacts f={chosen} />}
        next={
          chosen ? (
            <button className="secondary" onClick={p.next}>
              段 4：入口から追うへ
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
    </div>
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
        段 {n}：{STEPS[n - 1].title}
      </h2>
      <p>先に段 3 で機能（入口）を 1 つ選んでください。</p>
      <button className="secondary" onClick={back}>
        段 3 へ
      </button>
    </div>
  );
}

// 段 4：入口から追う
type Step4Props = {
  mapId: string;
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
  return (
    <div className="guide-grid">
      <Side
        n={4}
        title={STEPS[3].title}
        doing={<p>入口の関数を読み、中で何を呼ぶかを追います。最初は制御の流れ（何を、どの順で呼ぶか）だけ。データの中身はあとの段で見ます。</p>}
        look={
          <>
            <p>
              右のソースの光っているところが入口 <span className="mono wrap">{p.entry.split(".").slice(-1)[0]}</span> です。
            </p>
            <p>呼んでいる関数の名前に印を付けるつもりで読みます。</p>
          </>
        }
        ask={ask}
        question="入口から呼ばれる主な関数を、呼ばれる順に書き出してください。"
        answer={
          <div className="embedded">
            <p className="small">呼ばれる順の木です。場所を押すと、右にそのソースを出します。段 1 は層をまたぐところだけ、段 2 は全部です。</p>
            <FlowView
              mapId={p.mapId}
              entry={p.entry}
              zoom={zoom}
              onZoom={setZoom}
              onPick={() => {}}
              onSource={open}
              bare
            />
          </div>
        }
        next={
          <button className="secondary" onClick={p.next}>
            段 5：入出力と依存へ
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
    </div>
  );
}

// 段 5：入出力と依存
function Step5(p: {
  mapId: string;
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
  return (
    <div className="guide-grid">
      <Side
        n={5}
        title={STEPS[4].title}
        doing={<p>流れが分かったら、その機能の境目を確かめます。何を受け取り、何を返し、どのモジュールと外のライブラリに頼るか。</p>}
        look={<p>右のソースで、入口の引数・依存（Depends など）・return を見ます。</p>}
        ask={ask}
        question="この機能は何を受け取り、何を返し、何に頼っていますか。"
        answer={
          <div className="embedded">
            <IoView mapId={p.mapId} entry={p.entry} onPick={() => {}} onFlow={(e) => p.onOpen("flow", e)} />
          </div>
        }
        next={
          <button className="secondary" onClick={p.next}>
            段 6：テストと見本で確かめるへ
          </button>
        }
      />
      <section className="guide-material">
        {entryNode && <SourceView mapId={p.mapId} file={entryNode.file} focus={[entryNode.line, entryNode.line_end]} title="入口" />}
      </section>
    </div>
  );
}

// 段 6：テストと見本で確かめる
function Step6(p: { mapId: string; ask: (id: string) => Ask; again: () => void }) {
  const road = useAsync(() => api.roadmap(p.mapId), [p.mapId]);
  const items = road.data?.steps.find((s) => s.id === "check")?.items ?? [];
  const [pick, setPick] = useState<string>();
  const it = items.find((x) => x.node_id === pick) ?? items[0];
  const ask = it ? p.ask(`test:${it.node_id}`) : undefined;
  return (
    <div className="guide-grid">
      <Side
        n={6}
        title={STEPS[5].title}
        doing={<p>自分の理解を、テストと見本の使い方と照らします。テストは「この流れはこう動くはず」を書いた、いちばん確かな説明です。</p>}
        look={<p>右の上で、代表の入口に届くテストか見本を選びます（プログラムが、入口に近い順に選びました）。何を渡し、何を確かめているかを見ます。</p>}
        ask={ask}
        question="このテストは、流れのどこを確かめていますか。自分の予想と違ったところはありますか。"
        answer={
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
            <p className="small">ここまでで 1 つの機能を読み切りました。段 3 に戻って次の機能を選びます。</p>
            <button className="secondary" onClick={p.again}>
              段 3 で次の機能を選ぶ
            </button>
          </>
        }
      />
      <section className="guide-material">
        {road.loading && <p className="muted small">読み込み中…</p>}
        {!road.loading && items.length === 0 && <p className="muted">代表の入口に届くテストや見本は、地図にありません。</p>}
        <div className="chips" role="group" aria-label="テストと見本">
          {items.map((x) => (
            <button key={x.node_id} className="chip mono" aria-pressed={x.node_id === it?.node_id} onClick={() => setPick(x.node_id)}>
              {x.node_id.split(".").slice(-1)[0]}
            </button>
          ))}
        </div>
        {it && <SourceView mapId={p.mapId} file={it.file} focus={[it.line, it.line + 15]} title="テストか見本" />}
      </section>
    </div>
  );
}

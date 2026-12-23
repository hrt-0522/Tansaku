import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Course, type CourseChapter } from "../api";
import { CourseView, jumpBy, readingLine, stepAt } from "./CourseView";

const course: Course = {
  functions: 20,
  reachable: 17,
  explained: 17,
  unexplained: [],
  parts: [
    { id: "fastapi:app.main", name: "注文の受付機能", named_by: "llm", summary: "注文を受け付けます。", chapters: ["f1", "f2"], same_shape: ["app.main.alias"] },
  ],
  chapters: [
    { id: "intro", order: 0, kind: "intro", title: "これは何か", part: null, entry: null, steps: 0, metrics: {} },
    { id: "architecture", order: 1, kind: "architecture", title: "全体の作り", part: null, entry: null, steps: 0, metrics: {} },
    { id: "data", order: 2, kind: "data", title: "大事なデータ", part: null, entry: null, steps: 0, metrics: {} },
    { id: "f1", order: 3, kind: "feature", title: "GET /health", part: "fastapi:app.main", entry: "app.main.health", steps: 1, metrics: { new: 1, reach: 1 } },
    { id: "f2", order: 4, kind: "feature", title: "POST /orders", part: "fastapi:app.main", entry: "app.main.create", steps: 3, metrics: { new: 2, reach: 3 } },
    { id: "shared", order: 5, kind: "shared", title: "付録：共通の部品", part: null, entry: null, steps: 0, metrics: {} },
    { id: "gaps", order: 6, kind: "gaps", title: "付録：たどれないところ", part: null, entry: null, steps: 0, metrics: { unresolved: 0, unreachable: 3 } },
  ],
};

const step = (o: Partial<CourseChapter["steps"][number]>) => ({
  order: 1,
  node_id: "app.main.create",
  kind: "function",
  depth: 0,
  via: null,
  call_line: 0,
  file: "app/main.py",
  line: 10,
  line_end: 14,
  status: "explain" as const,
  ref: null,
  outside: [],
  ...o,
});

const f2: CourseChapter = {
  ...course.chapters[4],
  ai: {
    unverified: [],
    origin: "llm",
    intro: "注文を受けて保存する流れです。",
    prerequisites: [{ term: "依存の注入", explain: "部品を外から渡す書き方です。" }],
    flow: "入力は検査され、保存されます。",
    pitfalls: ["空の注文に気を付けます。"],
    questions: [{ q: "空の注文はどうなりますか。", a: "例外で止まります。" }],
  },
  items: [],
  steps: [
    step({ blocks: [{ kind: "if", line: 11, line_end: 12, depth: 0, label: "if not payload" }], exits: [{ kind: "raise", line: 12, text: "raise ValueError" }], ai: { what: "注文を受け取ります。", why: "入口を薄くするためです。", tip: "デコレーターで URL を結びます。" } }),
    step({ order: 2, node_id: "app.db.get", depth: 1, via: "app.main.create", call_line: 13, status: "explained", ref: "f1", branch: { kind: "if", line: 11, label: "if not payload" } }),
    step({ order: 3, node_id: "app.util.log", depth: 1, via: "app.main.create", status: "shared", ref: "shared" }),
  ],
};

beforeEach(() => {
  vi.spyOn(api, "course").mockResolvedValue(course);
  vi.spyOn(api, "chapter").mockImplementation(async (_m, id) => (id === "f2" ? f2 : { ...course.chapters[0], steps: [], items: [] }));
  vi.spyOn(api, "source").mockResolvedValue({ file: "app/main.py", start: 1, end: 3, total: 3, lines: ["a", "b", "c"] });
});

test("目次は、理解の到達点と、届く関数を全部説明することと、部ごとの章を出す", async () => {
  render(<CourseView mapId="m" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByText("注文の受付機能")).toBeInTheDocument();
  expect(screen.getByText(/届く関数 17 のうち 17/)).toBeInTheDocument();
  expect(screen.getByText(/各機能について、入口から/)).toBeInTheDocument();
  expect(screen.getByText("POST /orders")).toBeInTheDocument();
  expect(screen.getByText(/同じ形の入口 1/)).toBeInTheDocument();
});

test("章を押すと開く", async () => {
  const onChapter = vi.fn();
  render(<CourseView mapId="m" onChapter={onChapter} onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: /POST \/orders/ }));
  expect(onChapter).toHaveBeenCalledWith("f2");
});

test("機能の章は、ステップを呼ばれる順に、分かれ道・出口・AI の説明と、説明済みへのリンクつきで出す", async () => {
  const onChapter = vi.fn();
  render(<CourseView mapId="m" chapter="f2" onChapter={onChapter} onOpen={() => {}} />);
  expect(await screen.findByText("注文を受けて保存する流れです。")).toBeInTheDocument();
  expect(screen.getByText("注文を受け取ります。")).toBeInTheDocument();
  expect(screen.getByText("入口を薄くするためです。")).toBeInTheDocument();
  expect(screen.getByText("デコレーターで URL を結びます。")).toBeInTheDocument();
  expect(screen.getByText("依存の注入")).toBeInTheDocument();
  expect(screen.getByText("入力は検査され、保存されます。")).toBeInTheDocument();
  expect(screen.getByText("空の注文はどうなりますか。")).toBeInTheDocument();
  expect(screen.getAllByText("if not payload").length).toBeGreaterThan(0);
  expect(screen.getByText("raise ValueError")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /第 3 章で説明済み/ }));
  expect(onChapter).toHaveBeenCalledWith("f1");
  expect(screen.getByRole("button", { name: /付録：共通の部品/ })).toBeInTheDocument();
});

test("分かれ道と出口は、元のコードの行の順に 1 つの一覧で、字下げどおりに出す（Issue #200）", async () => {
  vi.spyOn(api, "chapter").mockResolvedValueOnce({
    ...f2,
    steps: [
      step({
        blocks: [
          { kind: "try", line: 302, line_end: 305, depth: 0, label: "try" },
          { kind: "except", line: 304, line_end: 305, depth: 0, label: "except PickerUnavailable as exc" },
        ],
        exits: [
          { kind: "return", line: 303, text: "return {\"path\": choose_folder(req.start)}", depth: 1 },
          { kind: "raise", line: 305, text: "raise ApiError(501) from None", depth: 1 },
        ],
      }),
    ],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  const list = await screen.findByRole("list", { name: "分かれ道と出口" });
  const rows = Array.from(list.querySelectorAll("li"));
  expect(rows.map((r) => r.querySelector(".outline-no")?.textContent)).toEqual(["302", "303", "304", "305"]);
  expect(rows.map((r) => r.style.getPropertyValue("--depth"))).toEqual(["0", "1", "0", "1"]);
  expect(rows[1].textContent).toContain("返す");
  expect(rows[3].textContent).toContain("例外で出る");
});

test("下げたステップには、どのステップの中で呼ばれるか・使われるかを書き添える（Issue #200）", async () => {
  vi.spyOn(api, "chapter").mockResolvedValueOnce({
    ...f2,
    steps: [
      step({ node_id: "app.main.choose" }),
      step({ order: 2, node_id: "app.main.ChooseRequest", kind: "class", depth: 1, via: "app.main.choose", edge: "depends" }),
      step({ order: 3, node_id: "app.fs.choose_folder", depth: 1, via: "app.main.choose", edge: "calls" }),
    ],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByText("1 の choose の中で使う")).toBeInTheDocument();
  expect(screen.getByText("1 の choose から呼ばれる")).toBeInTheDocument();
});

test("ステップはカードで、字下げしたカードは段の数だけ線で呼ぶ側とつなぐ（Issue #202）", async () => {
  vi.spyOn(api, "chapter").mockResolvedValueOnce({
    ...f2,
    steps: [
      step({ node_id: "app.main.choose" }),
      step({ order: 2, node_id: "app.main.ChooseRequest", kind: "class", depth: 1, via: "app.main.choose", edge: "depends" }),
      step({ order: 3, node_id: "app.fs.pick", depth: 2, via: "app.main.ChooseRequest", edge: "calls" }),
      step({ order: 4, node_id: "app.fs.choose_folder", depth: 1, via: "app.main.choose", edge: "calls" }),
    ],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  await screen.findByText("1 の choose の中で使う");
  const cards = Array.from(document.querySelectorAll<HTMLElement>(".walk-step"));
  expect(cards.map((c) => c.style.getPropertyValue("--depth"))).toEqual(["0", "1", "2", "1"]);
  // 縦の線は、同じ親の下にまだ続きがある段だけ通す（2 → 4 へ続く線が 2 と 3 を通る）
  expect(cards.map((c) => c.querySelectorAll(".walk-rail").length)).toEqual([0, 1, 1, 0]);
  expect(cards.map((c) => c.querySelectorAll(".walk-elbow").length)).toEqual([0, 1, 1, 1]);
  expect(cards.every((c) => c.querySelector(".walk-card") !== null)).toBe(true);
});

test("外の呼び出しは同じ名前を 1 つにまとめて、たたんでおく（Issue #202）", async () => {
  const out = (raw: string, line: number) => ({ raw, status: "external", line, target: null, reason: null });
  vi.spyOn(api, "chapter").mockResolvedValueOnce({
    ...f2,
    steps: [step({ outside: [out("router.patch", 1), out("HTTPException", 2), out("HTTPException", 3)] })],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByText("このリポジトリの外の呼び出し（2）")).toBeInTheDocument();
  expect(screen.getAllByText("HTTPException")).toHaveLength(1);
  expect(screen.getByText("コードを開く：")).toBeInTheDocument();
});

test("読み終えた印をサーバーに残し、次の章へ進める", async () => {
  const onChapter = vi.fn();
  render(<CourseView mapId="m" chapter="f2" onChapter={onChapter} onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: /読み終えた/ }));
  await waitFor(() => expect(api.putProgress).toHaveBeenCalledWith("m", "course.read", ["f2"]));
  expect(onChapter).toHaveBeenCalledWith("shared");
});


test("第 0 章は、プロダクトの目的・使い方（章へつなぐ）・用語集・技術を出す", async () => {
  const onChapter = vi.fn();
  vi.spyOn(api, "chapter").mockResolvedValue({
    ...course.chapters[0],
    steps: [],
    items: [],
    ai: {
      unverified: [],
      origin: "llm",
      product: { purpose: "注文を受け付ける API です。", problem: "手作業を減らします。", users: "店が使います。" },
      use_cases: [{ title: "注文する", story: "品物を選んで注文します。", entry: "app.main.create", chapter: "f2" }],
      glossary: [{ term: "注文", meaning: "品物と数のまとまりです。" }],
      stack: [{ name: "FastAPI", role: "HTTP の入口を作ります。" }],
    },
  });
  render(<CourseView mapId="m" chapter="intro" onChapter={onChapter} onOpen={() => {}} />);
  expect(await screen.findByText("注文を受け付ける API です。")).toBeInTheDocument();
  expect(screen.getByText("品物と数のまとまりです。")).toBeInTheDocument();
  expect(screen.getByText("FastAPI")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "この使い方の章を読む" }));
  expect(onChapter).toHaveBeenCalledWith("f2");
});

test("使える人と、ほかの章で説明したステップの要点を出す（Issue #182）", async () => {
  vi.spyOn(api, "chapter").mockResolvedValue({
    ...f2,
    ai: { ...f2.ai!, access: "管理者だけが使えます。" },
    steps: [f2.steps[0], { ...f2.steps[1], ai: { recap: "注文を保存します。" } }, f2.steps[2]],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByText("管理者だけが使えます。")).toBeInTheDocument();
  expect(screen.getByText("使える人")).toBeInTheDocument();
  expect(screen.getByText("注文を保存します。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /第 3 章で説明済み/ })).toBeInTheDocument();
});


test("読む線の上にあるステップを選ぶ（ページを読み進めるとコードがついてくる。Issue #212）", () => {
  const cards = [
    { order: 1, top: -400, bottom: -20 },
    { order: 2, top: -10, bottom: 120 },
    { order: 3, top: 130, bottom: 400 },
  ];
  expect(stepAt(cards, 100)).toBe(2);
  expect(stepAt(cards, 135)).toBe(3);
  expect(stepAt(cards, -500)).toBe(1); // まだ最初のカードより上
  expect(stepAt([], 100)).toBeNull();
});


test("読む線は、見えている範囲の上から 3 分の 1 あたり（Issue #214）", () => {
  // 横に並ぶとき：見えている範囲 100〜1000 の 3 分の 1
  expect(readingLine({ top: 100, bottom: 1000 }, null)).toBe(400);
  // コードが上に並ぶとき：コードの欄の下 400 から 1000 までの 3 分の 1
  expect(readingLine({ top: 100, bottom: 1000 }, 400)).toBe(600);
});


test("コードの欄には、幅と高さを変える仕切りがある（Issue #216）", async () => {
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByRole("separator", { name: "ステップとコードの幅" })).toHaveAttribute("aria-valuemin", "260");
  expect(screen.getByRole("separator", { name: "コードの高さ" })).toBeInTheDocument();
});

test("章の終わりに確認の問題を出し、選んで答え合わせをすると正解と見るステップを出す（Issue #224）", async () => {
  vi.spyOn(api, "chapter").mockResolvedValue({
    ...f2,
    checks: [
      {
        id: "order-3",
        kind: "order",
        prompt: "`create` の中で、`get` の次に呼ばれる関数はどれですか。",
        choices: ["save", "log", "health"],
        answer: [1],
        multi: false,
        step: 3,
        explain: "ステップ 2 の `get` のあと、ステップ 3 で `log` が呼ばれます。",
      },
      {
        id: "impact-2",
        kind: "impact",
        prompt: "`get` を書き換えると、この章のほかに影響が出る章はどれですか。当てはまるものを全部選んでください。",
        choices: ["第 3 章 GET /health", "第 9 章 GET /items", "第 7 章 GET /users"],
        answer: [0, 2],
        multi: true,
        step: 2,
        explain: "`get` は、この章のほかに 2 の章で使われています。",
      },
    ],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByRole("heading", { name: "理解を確かめる" })).toBeInTheDocument();
  expect(screen.getByText("2 問")).toBeInTheDocument();
  // 選ぶまでは正解を出さない
  expect(screen.queryByText(/ステップ 3 で/)).not.toBeInTheDocument();
  const first = screen.getByRole("group", { name: /の次に呼ばれる関数/ });
  const check = within(first).getByRole("button", { name: "答え合わせ" });
  expect(check).toBeDisabled();
  await userEvent.click(within(first).getByRole("radio", { name: "save" }));
  await userEvent.click(check);
  expect(within(first).getByText("正解は次のとおりです。")).toBeInTheDocument();
  expect(within(first).getByText(/ステップ 3 で/)).toBeInTheDocument();
  expect(within(first).getByRole("button", { name: "ステップ 3 を見る" })).toBeInTheDocument();
  // 全部選ぶ問題は、当てはまるものをすべて選ぶと正解
  const second = screen.getByRole("group", { name: /影響が出る章/ });
  await userEvent.click(within(second).getByRole("checkbox", { name: "第 3 章 GET /health" }));
  await userEvent.click(within(second).getByRole("checkbox", { name: "第 7 章 GET /users" }));
  await userEvent.click(within(second).getByRole("button", { name: "答え合わせ" }));
  expect(within(second).getByText("正解です。")).toBeInTheDocument();
  expect(screen.getByText("2 問中 1 問正解")).toBeInTheDocument();
  // やり直せる
  await userEvent.click(within(first).getByRole("button", { name: "やり直す" }));
  expect(within(first).queryByText("正解は次のとおりです。")).not.toBeInTheDocument();
});

test("「ステップ N を見る」は、ステップの頭を読む線の少し上（コードの欄より下）に止める（Issue #235）", () => {
  // コードが上に止まる形：欄の高さ 400。見出しが欄に隠れないよう、欄の下の読む線の少し上へ
  const view = { top: 60, bottom: 960 };
  const line = readingLine(view, 460);
  expect(jumpBy(view, 400, 1500)).toBe(1500 - (line - 16));
  expect(1500 - jumpBy(view, 400, 1500)).toBeGreaterThan(460);
  // 横に並ぶ形：見えている範囲の上から 3 分の 1 の少し上へ
  expect(jumpBy(view, null, 1500)).toBe(1500 - (readingLine(view, null) - 16));
});

test("以前の章でも共通処理の本文と他の章からの要点を読める", async () => {
  vi.spyOn(api, "chapter").mockResolvedValue({
    ...f2,
    ai: { ...f2.ai!, previous: true },
    steps: [
      { ...f2.steps[2], order: 1, ai: { what: "共通処理の本文です。" } },
      { ...f2.steps[2], order: 2, ai: { recap: "共通処理の要点です。" } },
    ],
  });
  render(<CourseView mapId="m" chapter="f2" onChapter={() => {}} onOpen={() => {}} />);
  expect(await screen.findByText("以前の解説")).toBeInTheDocument();
  expect(screen.getByText("共通処理の本文です。")).toBeInTheDocument();
  expect(screen.getByText("共通処理の要点です。")).toBeInTheDocument();
});

test("旧版の全件を再度開くと、次回生成から外した補助入口の章と本文も読める", async () => {
  const saved = { ...course.chapters[4], title: "main scripts.build_docs", entry: "scripts.build_docs" };
  vi.mocked(api.course).mockResolvedValue({ ...course, chapters: [...course.chapters.slice(0, 4), saved] });
  vi.mocked(api.chapter).mockResolvedValue({
    ...f2, title: saved.title, entry: saved.entry, ai: { ...f2.ai!, previous: true },
    steps: [step({ node_id: "scripts.build_docs.docs", ai: { what: "この関数の働きです。" } })],
  });
  vi.spyOn(api, "insights").mockResolvedValue({
    provider: "codex", consent: true, status: "idle", previous: true, progress: { done: 0, total: 2 },
    chapters: { done: 0, total: 2 }, error: null, overview: null, modules: {}, features: {},
    dropped: 0, omitted: 0, source_sent: true,
    scripts: {
      items: [{ id: saved.entry, file: "scripts/build_docs.py", steps: 2 }], excluded: [saved.entry],
      pending: false, empty: false, chapters: 1, steps: 2,
    },
  });
  vi.spyOn(api, "llm").mockResolvedValue({ configured: false, kind: null, last4: null });
  const start = vi.spyOn(api, "startInsights");
  const save = vi.spyOn(api, "saveScripts");
  const onChapter = vi.fn();
  const props = { mapId: "m", onChapter, onOpen: vi.fn() };
  const { rerender } = render(<CourseView {...props} />);
  expect(await screen.findByText(/次回の生成.*1 機能章/)).toBeInTheDocument();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  await userEvent.click(await screen.findByRole("button", { name: /main scripts.build_docs/ }));
  expect(onChapter).toHaveBeenCalledWith(saved.id);
  rerender(<CourseView {...props} chapter={saved.id} />);
  expect(await screen.findByText("以前の解説")).toBeInTheDocument();
  expect(screen.getByText("この関数の働きです。")).toBeInTheDocument();
  expect(start).not.toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
});

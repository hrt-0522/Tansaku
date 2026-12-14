import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { api, type Course, type CourseChapter } from "../api";
import { CourseView } from "./CourseView";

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

test("機能の章は、歩みを呼ばれる順に、分かれ道・出口・AI の説明と、説明済みへのリンクつきで出す", async () => {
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

test("使える人と、ほかの章で説明した歩の要点を出す（Issue #182）", async () => {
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

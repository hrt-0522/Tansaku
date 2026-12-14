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
    { id: "gaps", order: 6, kind: "gaps", title: "付録：地図で追えないところ", part: null, entry: null, steps: 0, metrics: { unresolved: 0, unreachable: 3 } },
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
  narration: { summary: "注文を受けて保存する流れです。", summary_unverified: [], origin: "llm" },
  items: [],
  steps: [
    step({ blocks: [{ kind: "if", line: 11, line_end: 12, depth: 0, label: "if not payload" }], exits: [{ kind: "raise", line: 12, text: "raise ValueError" }], text: { text: "注文を受け取ります。", unverified: [], origin: "llm" } }),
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

import type { FlowRow } from "./api";
import { buildFlowTree } from "./flowTree";

const row = (depth: number, src: string, dst: string | null, status = "resolved", line = 1): FlowRow => ({
  depth, src, dst, kind: "calls", status, reason: null, raw: dst ? null : "x()", line, origin: "program", confidence: null,
});

test("入口から深さ順に、呼ぶ先の下に並べる", () => {
  const rows = [row(1, "e", "a", "resolved", 2), row(1, "e", "b", "resolved", 5), row(2, "a", "c"), row(2, "b", null, "external")];
  const tree = buildFlowTree("e", rows);
  expect(tree.map((t) => [t.indent, t.row.dst ?? t.row.raw])).toEqual([
    [0, "a"],
    [1, "c"],
    [0, "b"],
    [1, "x()"],
  ]);
});

test("同じ点を二度開かない（循環しても終わる）", () => {
  const rows = [row(1, "e", "a"), row(2, "a", "e"), row(2, "a", "a")];
  const tree = buildFlowTree("e", rows);
  expect(tree).toHaveLength(3);
  expect(tree.filter((t) => t.expanded)).toHaveLength(1);
});

import type { FlowRow } from "./api";

export type TreeLine = { indent: number; row: FlowRow; expanded: boolean; no: number }; // no：同じ呼ぶ元の中で何番目に呼ぶか

// 入口から、呼ぶ先の下に呼ばれる先を並べる。同じ点は最初の 1 回だけ開く（循環しても終わる）。
export function buildFlowTree(entry: string, rows: FlowRow[]): TreeLine[] {
  const out = new Map<string, FlowRow[]>();
  for (const r of rows) {
    const list = out.get(r.src) ?? [];
    list.push(r);
    out.set(r.src, list);
  }
  for (const list of out.values()) list.sort((a, b) => a.line - b.line);
  const opened = new Set<string>([entry]);
  const lines: TreeLine[] = [];
  const walk = (src: string, indent: number) => {
    (out.get(src) ?? []).forEach((r, i) => {
      const open = r.dst !== null && !opened.has(r.dst) && (out.get(r.dst)?.length ?? 0) > 0;
      lines.push({ indent, row: r, expanded: open, no: i + 1 });
      if (open && r.dst) {
        opened.add(r.dst);
        walk(r.dst, indent + 1);
      }
    });
  };
  walk(entry, 0);
  return lines;
}

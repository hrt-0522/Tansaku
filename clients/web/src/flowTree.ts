import type { FlowRow } from "./api";

export type TreeLine = { indent: number; row: FlowRow; expanded: boolean };

// 入口から、呼ぶ先の下に呼ばれる先を並べる。同じ点は最初の 1 回だけ開く（循環しても終わる）。
export function buildFlowTree(entry: string, rows: FlowRow[]): TreeLine[] {
  const out = new Map<string, FlowRow[]>();
  for (const r of rows) {
    const list = out.get(r.src) ?? [];
    list.push(r);
    out.set(r.src, list);
  }
  const opened = new Set<string>([entry]);
  const lines: TreeLine[] = [];
  const walk = (src: string, indent: number) => {
    for (const r of out.get(src) ?? []) {
      const open = r.dst !== null && !opened.has(r.dst) && (out.get(r.dst)?.length ?? 0) > 0;
      lines.push({ indent, row: r, expanded: open });
      if (open && r.dst) {
        opened.add(r.dst);
        walk(r.dst, indent + 1);
      }
    }
  };
  walk(entry, 0);
  return lines;
}

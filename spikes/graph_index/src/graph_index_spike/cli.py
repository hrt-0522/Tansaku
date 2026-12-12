"""コマンド：リポジトリを読み、入口・流れ・届かない関数を出す。"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from .adapters.duckdb_store import DuckDBGraphStore
from .application import index_repository

_MARK = {"resolved": "", "candidate": " [候補]", "unresolved": " [結べない]", "external": " [外]"}


def _tree(rows, entry: str, show_external: bool) -> list[str]:
    by_src = defaultdict(list)
    for r in rows:
        if r.status == "external" and not show_external:
            continue
        by_src[r.src].append(r)
    out, seen = [entry], {entry}

    def walk(node: str, indent: int) -> None:
        for r in by_src.get(node, []):
            label = r.dst or r.raw
            why = f"（{r.reason}）" if r.reason and r.status != "resolved" else ""
            via = "" if r.kind == "calls" else f" <{r.kind}>"
            again = " …" if r.dst in seen and r.dst else ""
            out.append(f"{'  ' * indent}└ {label}{via}{_MARK[r.status]}{why}{again}  :{r.line}")
            if r.dst and r.dst not in seen:
                seen.add(r.dst)
                walk(r.dst, indent + 1)

    walk(entry, 1)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="graph-index", description=__doc__)
    ap.add_argument("root", type=Path, help="読む Python のリポジトリ")
    ap.add_argument("--db", default=":memory:", help="DuckDB のファイル（既定はメモリ）")
    ap.add_argument("--trace", action="append", default=[], help="流れを追う入口の id")
    ap.add_argument("--trace-all", action="store_true", help="すべての入口の流れを出す")
    ap.add_argument("--max-depth", type=int, default=50)
    ap.add_argument("--show-external", action="store_true")
    ap.add_argument("--json", action="store_true", help="数字だけを JSON で出す")
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    graph = index_repository(a.root)
    t1 = time.perf_counter()
    store = DuckDBGraphStore(a.db)
    store.save(graph)
    t2 = time.perf_counter()
    unreachable = store.unreachable_report()
    t3 = time.perf_counter()
    stats = store.stats() | {
        "unreachable_functions": len(unreachable),
        "unreachable_by_hint": dict(Counter(h for _, h in unreachable)),
        "seconds_index": round(t1 - t0, 3),
        "seconds_save": round(t2 - t1, 3),
        "seconds_coverage": round(t3 - t2, 3),
    }
    if a.json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0

    print("# 数字")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print("\n# 入口")
    for e in sorted(graph.entry_points, key=lambda e: (e.framework, e.path or "", e.node_id)):
        where = f"{e.method} {e.path}" if e.method else e.kind
        print(f"- [{e.framework}] {where}  → {e.node_id}")
    targets = list(a.trace)
    if a.trace_all:
        targets += [e.node_id for e in graph.entry_points]
    for t in targets:
        t4 = time.perf_counter()
        rows = store.trace(t, a.max_depth)
        ms = (time.perf_counter() - t4) * 1000
        print(f"\n# 流れ：{t}（{len(rows)} 本、{ms:.1f} ms）")
        print("\n".join(_tree(rows, t, a.show_external)))
    print(f"\n# どの入口からも届かない関数（{len(unreachable)}）")
    for u, hint in unreachable:
        print(f"- {u}  （{hint}）")
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

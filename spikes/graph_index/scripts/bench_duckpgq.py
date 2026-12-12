"""再帰 CTE と DuckPGQ で、入口から届く点を求める速さと結果を比べる（スパイクの計測用）。

使い方: uv run python scripts/bench_duckpgq.py <リポジトリ> [--entries N]
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore
from graph_index_spike.application import index_repository


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--entries", type=int, default=50)
    a = ap.parse_args()
    s = DuckDBGraphStore(":memory:")
    s.save(index_repository(a.root))
    con = s.con
    con.execute("INSTALL duckpgq FROM community")
    con.execute("LOAD duckpgq")
    con.execute("""
        CREATE TABLE flow AS
        SELECT DISTINCT e.src, e.dst FROM edges e
        JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
        WHERE e.kind IN ('calls', 'depends', 'references', 'decorated_by', 'contains')
          AND e.status IN ('resolved', 'candidate')
          AND (e.kind <> 'contains' OR e.src_kind = 'function')
    """)
    con.execute("""
        CREATE PROPERTY GRAPH code VERTEX TABLES (nodes)
        EDGE TABLES (flow SOURCE KEY (src) REFERENCES nodes (id)
                          DESTINATION KEY (dst) REFERENCES nodes (id) LABEL flows)
    """)
    entries = [
        r[0]
        for r in con.execute(
            "SELECT DISTINCT node_id FROM entry_points ORDER BY node_id LIMIT ?", [a.entries]
        ).fetchall()
    ]
    t_cte = t_pgq = 0.0
    same = 0
    for ent in entries:
        t0 = time.perf_counter()
        rows = s.trace(ent)
        cte = {r.dst for r in rows if r.dst and r.status in ("resolved", "candidate")} | {ent}
        t1 = time.perf_counter()
        pgq = {
            r[0]
            for r in con.execute(
                "FROM GRAPH_TABLE (code MATCH p = ANY SHORTEST "
                "(a:nodes WHERE a.id = $ent)-[e:flows]->*(b:nodes) COLUMNS (b.id))",
                {"ent": ent},
            ).fetchall()
        }
        t2 = time.perf_counter()
        t_cte += t1 - t0
        t_pgq += t2 - t1
        cte &= {r[0] for r in con.execute("SELECT id FROM nodes").fetchall()}
        same += cte == pgq
    n = len(entries)
    print(f"entries={n} same_result={same}/{n}")
    print(f"recursive_cte_ms_avg={t_cte / n * 1000:.1f} duckpgq_ms_avg={t_pgq / n * 1000:.1f}")


if __name__ == "__main__":
    main()

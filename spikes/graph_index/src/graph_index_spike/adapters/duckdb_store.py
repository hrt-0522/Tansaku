"""GraphStore の DuckDB のアダプター。流れは再帰 CTE で追う。"""

from __future__ import annotations

import duckdb
import pyarrow as pa

from ..domain import Graph, TraceRow

# 流れとしてたどるつながり（関数 → 関数）。contains は「関数の中の関数」だけたどる
_WALK = "('calls', 'depends', 'references', 'decorated_by', 'contains')"
_WALK_STATUS = "('resolved', 'candidate')"

_SCHEMA = """
CREATE TABLE nodes (
    id VARCHAR PRIMARY KEY, kind VARCHAR, name VARCHAR, path VARCHAR,
    line_start INTEGER, line_end INTEGER, parent VARCHAR
);
CREATE TABLE edges (
    src VARCHAR, dst VARCHAR, kind VARCHAR, status VARCHAR, reason VARCHAR,
    raw VARCHAR, line INTEGER, src_kind VARCHAR
);
CREATE TABLE entry_points (
    node_id VARCHAR, framework VARCHAR, kind VARCHAR, method VARCHAR, path VARCHAR
);
"""

# 段ごとの最短の深さを、(点, 深さ) の UNION で求める。深さに上限があるので輪でも止まる
_REACH = f"""
reach(node, depth) AS (
    SELECT id, 0 FROM seeds
    UNION
    SELECT e.dst, r.depth + 1
    FROM reach r JOIN edges e ON e.src = r.node
    WHERE e.dst IS NOT NULL AND e.kind IN {_WALK} AND e.status IN {_WALK_STATUS}
      AND (e.kind <> 'contains' OR e.src_kind = 'function')
      AND r.depth < ?
),
best AS (SELECT node, min(depth) AS depth FROM reach GROUP BY node)
"""


class DuckDBGraphStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.con = duckdb.connect(path)

    def close(self) -> None:
        self.con.close()

    def save(self, graph: Graph) -> None:
        for t in ("nodes", "edges", "entry_points"):
            self.con.execute(f"DROP TABLE IF EXISTS {t}")
        self.con.execute(_SCHEMA)
        kinds = {n.id: n.kind for n in graph.nodes}
        seen: set[str] = set()
        nodes = []
        for n in graph.nodes:
            if n.id in seen:  # 同じ名前の再定義（if の中の def など）は最初の 1 つ
                continue
            seen.add(n.id)
            nodes.append((n.id, n.kind, n.name, n.path, n.line_start, n.line_end, n.parent))
        self._insert("nodes", nodes)
        self._insert(
            "edges",
            [(e.src, e.dst, e.kind, e.status, e.reason, e.raw, e.line, kinds.get(e.src))
             for e in graph.edges],
        )
        self._insert(
            "entry_points",
            [(p.node_id, p.framework, p.kind, p.method, p.path) for p in graph.entry_points],
        )

    def _insert(self, table: str, rows: list[tuple]) -> None:
        """Arrow の表を経て一度に入れる（executemany は 1 行ずつで遅い）。"""
        if not rows:
            return
        cols = [c[0] for c in self.con.execute(f"DESCRIBE {table}").fetchall()]
        batch = pa.table({c: [r[i] for r in rows] for i, c in enumerate(cols)})  # noqa: F841
        self.con.execute(f"INSERT INTO {table} SELECT * FROM batch")

    def trace(self, entry_id: str, max_depth: int = 50) -> list[TraceRow]:
        """入口から届くつながりを、最短の深さで 1 回ずつ返す。結べないつながりも返す。"""
        sql = f"""
        WITH RECURSIVE seeds AS (SELECT ? AS id), {_REACH}
        SELECT b.depth + 1, e.src, e.dst, e.kind, e.status, e.reason, e.raw, e.line
        FROM best b JOIN edges e ON e.src = b.node
        WHERE e.kind IN {_WALK} AND (e.kind <> 'contains' OR e.src_kind = 'function')
          AND b.depth < ?
        ORDER BY b.depth, e.src, e.line, e.dst
        """
        rows = self.con.execute(sql, [entry_id, max_depth, max_depth]).fetchall()
        return [TraceRow(*r) for r in rows]

    def unreachable_functions(self) -> list[str]:
        """どの入口からも届かない関数（抜けの検査）。"""
        sql = f"""
        WITH RECURSIVE seeds AS (SELECT DISTINCT node_id AS id FROM entry_points), {_REACH}
        SELECT n.id FROM nodes n
        WHERE n.kind = 'function' AND n.id NOT IN (SELECT node FROM best)
        ORDER BY n.id
        """
        return [r[0] for r in self.con.execute(sql, [1000]).fetchall()]

    def stats(self) -> dict:
        q = self.con.execute
        out: dict = {}
        for kind, n in q("SELECT kind, count(*) FROM nodes GROUP BY kind").fetchall():
            out[f"nodes_{kind}"] = n
        for status, n in q(
            "SELECT status, count(*) FROM edges WHERE kind = 'calls' GROUP BY status"
        ).fetchall():
            out[f"calls_{status}"] = n
        for k in ("resolved", "candidate", "unresolved", "external"):
            out.setdefault(f"calls_{k}", 0)
        out["entry_points"] = q("SELECT count(*) FROM entry_points").fetchone()[0]
        out["unresolved_by_reason"] = dict(q(
            "SELECT coalesce(reason, '-'), count(*) FROM edges WHERE status = 'unresolved' "
            "AND kind = 'calls' GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall())
        # 候補は 1 つの呼び出しが何本にも分かれるので、呼び出し（src, line, raw）の数で数える
        out["call_sites_candidate"] = q(
            "SELECT count(*) FROM (SELECT DISTINCT src, line, raw FROM edges "
            "WHERE kind = 'calls' AND status = 'candidate')"
        ).fetchone()[0]
        return out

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
    line_start INTEGER, line_end INTEGER, parent VARCHAR, module VARCHAR
);
CREATE TABLE edges (
    src VARCHAR, dst VARCHAR, kind VARCHAR, status VARCHAR, reason VARCHAR,
    raw VARCHAR, line INTEGER, src_kind VARCHAR
);
CREATE TABLE entry_points (
    node_id VARCHAR, framework VARCHAR, kind VARCHAR, method VARCHAR, path VARCHAR
);
"""

# 流れ（trace）でたどるつながり
_FLOW_EDGES = f"""
flow_edges(src, dst) AS (
    SELECT src, dst FROM edges
    WHERE dst IS NOT NULL AND kind IN {_WALK} AND status IN {_WALK_STATUS}
      AND (kind <> 'contains' OR src_kind = 'function')
)
"""

# 抜けの検査では、Python の読み込みの動きも足す。
# 関数が動くなら、その関数のモジュールは読み込まれている（モジュールの直下のコードが動く）。
# モジュールを import すると、そのモジュールも読み込まれる（関数を import しただけでは関数は動かない）
_COVER_EDGES = f"""
cover_edges(src, dst) AS (
    SELECT src, dst FROM edges
    WHERE dst IS NOT NULL AND kind IN {_WALK} AND status IN {_WALK_STATUS}
      AND (kind <> 'contains' OR src_kind = 'function')
    UNION ALL
    SELECT id, module FROM nodes WHERE kind <> 'module'
    UNION ALL
    -- __init__ が動けば、そのクラスの値ができている（__eq__ などはクラスからたどる）
    SELECT id, parent FROM nodes WHERE kind = 'function' AND name IN ('__init__', '__new__')
    UNION ALL
    SELECT e.src, n.module FROM edges e JOIN nodes n ON n.id = e.dst
    WHERE e.kind = 'imports' AND e.status = 'resolved'
)
"""


def _reach(edge_table: str) -> str:
    """段ごとの最短の深さを、(点, 深さ) の UNION で求める。深さに上限があるので輪でも止まる。"""
    return f"""
reach(node, depth) AS (
    SELECT id, 0 FROM seeds
    UNION
    SELECT e.dst, r.depth + 1
    FROM reach r JOIN {edge_table} e ON e.src = r.node
    WHERE r.depth < ?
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
        parents = {n.id: n.parent for n in graph.nodes}

        def module_of(i: str) -> str:
            while parents.get(i):
                i = parents[i]
            return i

        seen: set[str] = set()
        nodes = []
        for n in graph.nodes:
            if n.id in seen:  # 同じ名前の再定義（if の中の def など）は最初の 1 つ
                continue
            seen.add(n.id)
            nodes.append(
                (n.id, n.kind, n.name, n.path, n.line_start, n.line_end, n.parent, module_of(n.id))
            )
        self._insert("nodes", nodes)
        self._insert(
            "edges",
            [
                (e.src, e.dst, e.kind, e.status, e.reason, e.raw, e.line, kinds.get(e.src))
                for e in graph.edges
            ],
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
        WITH RECURSIVE seeds AS (SELECT ? AS id), {_FLOW_EDGES}, {_reach("flow_edges")}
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
        return [i for i, _ in self.unreachable_report()]

    def unreachable_report(self) -> list[tuple[str, str]]:
        """届かない関数と、決まった手順で付けた手がかり。

        - external_decorator：外のデコレーターが付いている（フレームワークが呼ぶことが多い）
        - no_inbound：どこからも呼ばれず、参照もされない（使われていないか、結べていない）
        - only_from_unreached：呼ぶのは届かない関数だけ
        """
        sql = f"""
        WITH RECURSIVE seeds AS (SELECT DISTINCT node_id AS id FROM entry_points),
        {_COVER_EDGES}, {_reach("cover_edges")}
        SELECT n.id,
          CASE
            WHEN EXISTS (SELECT 1 FROM edges d WHERE d.src = n.id AND d.kind = 'decorated_by'
                         AND d.status = 'external'
                         AND d.raw NOT IN ('staticmethod', 'classmethod', 'property'))
              THEN 'external_decorator'
            WHEN NOT EXISTS (SELECT 1 FROM edges i WHERE i.dst = n.id
                             AND i.kind IN ('calls', 'depends', 'references', 'decorated_by'))
              THEN 'no_inbound'
            ELSE 'only_from_unreached'
          END
        FROM nodes n
        WHERE n.kind = 'function' AND n.id NOT IN (SELECT node FROM best)
        ORDER BY n.id
        """
        return [(r[0], r[1]) for r in self.con.execute(sql, [1000]).fetchall()]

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
        out["unresolved_by_reason"] = dict(
            q(
                "SELECT coalesce(reason, '-'), count(*) FROM edges WHERE status = 'unresolved' "
                "AND kind = 'calls' GROUP BY 1 ORDER BY 2 DESC"
            ).fetchall()
        )
        # 候補は 1 つの呼び出しが何本にも分かれるので、呼び出し（src, line, raw）の数で数える
        out["call_sites_candidate"] = q(
            "SELECT count(*) FROM (SELECT DISTINCT src, line, raw FROM edges "
            "WHERE kind = 'calls' AND status = 'candidate')"
        ).fetchone()[0]
        return out

"""DuckDB の置き場（ADR 0011）。流れは再帰 CTE でたどる。入れるのは Arrow で（executemany の約 40 倍速い）。"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from tansaku.application.ports import Origin as SourceOrigin
from tansaku.application.ports import SourceRecord, StoreBusy
from tansaku.domain.map import (
    ClassShape,
    CodeMap,
    Confidence,
    Edge,
    EdgeKind,
    EdgeStatus,
    EntryPoint,
    MapKey,
    Node,
    NodeKind,
    Origin,
)
from tansaku.domain.readings import Reading, Readings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS maps (
    map_id VARCHAR PRIMARY KEY, repo VARCHAR, commit_id VARCHAR,
    schema_version INTEGER, adapters VARCHAR[]
);
CREATE TABLE IF NOT EXISTS nodes (
    map_id VARCHAR, id VARCHAR, kind VARCHAR, name VARCHAR, path VARCHAR,
    line_start INTEGER, line_end INTEGER, parent VARCHAR
);
ALTER TABLE nodes ADD COLUMN IF NOT EXISTS class_shape VARCHAR DEFAULT 'unknown';
CREATE TABLE IF NOT EXISTS edges (
    map_id VARCHAR, src VARCHAR, dst VARCHAR, kind VARCHAR, status VARCHAR, reason VARCHAR,
    raw VARCHAR, line INTEGER, origin VARCHAR, confidence VARCHAR, target VARCHAR
);
ALTER TABLE edges ADD COLUMN IF NOT EXISTS target VARCHAR;
ALTER TABLE edges ADD COLUMN IF NOT EXISTS route_methods VARCHAR[];
ALTER TABLE edges ADD COLUMN IF NOT EXISTS route_path VARCHAR;
CREATE TABLE IF NOT EXISTS sources (
    id VARCHAR PRIMARY KEY, root VARCHAR, kind VARCHAR, source VARCHAR, ref VARCHAR,
    commit_id VARCHAR, excluded JSON, samples JSON,
    repo VARCHAR, map_commit VARCHAR, schema_version INTEGER, adapters VARCHAR[],
    summary JSON, updated_at VARCHAR
);
CREATE TABLE IF NOT EXISTS readings (
    id VARCHAR PRIMARY KEY, repo VARCHAR, current_json JSON, previous_json JSON
);
CREATE TABLE IF NOT EXISTS progress (
    map_id VARCHAR, key VARCHAR, value JSON, updated_at VARCHAR, PRIMARY KEY (map_id, key)
);
CREATE TABLE IF NOT EXISTS entry_points (
    map_id VARCHAR, node_id VARCHAR, framework VARCHAR, kind VARCHAR, method VARCHAR,
    path VARCHAR
);
ALTER TABLE entry_points ADD COLUMN IF NOT EXISTS route_name VARCHAR;
"""

_NODE_COLS = [
    "id",
    "kind",
    "name",
    "path",
    "line_start",
    "line_end",
    "parent",
    "class_shape",
]
_EDGE_COLS = [
    "src",
    "dst",
    "kind",
    "status",
    "reason",
    "raw",
    "line",
    "origin",
    "confidence",
    "target",
    "route_methods",
    "route_path",
]
_ENTRY_COLS = ["node_id", "framework", "kind", "method", "path", "route_name"]
_TABLES = ("nodes", "edges", "entry_points")


def map_id(key: MapKey) -> str:
    text = "\0".join([key.repo, key.commit, str(key.schema_version), *key.adapters])
    return hashlib.sha256(text.encode()).hexdigest()[:32]


WAIT_SECONDS = 10.0


def _connect(path: str, wait_seconds: float) -> duckdb.DuckDBPyConnection:
    """ほかのプロセスが鍵を持つ間は、少しずつ間を空けてやり直す（Issue #90）。"""
    deadline = time.monotonic() + wait_seconds
    pause = 0.05
    while True:
        try:
            return duckdb.connect(path)
        except duckdb.IOException as e:
            if "lock" not in str(e).lower():
                raise
            if time.monotonic() >= deadline:
                raise StoreBusy(
                    "ほかの Tansaku が地図のファイルを使っています。少し待ってからやり直してください"
                ) from None
            time.sleep(min(pause, max(deadline - time.monotonic(), 0.01)))
            pause = min(pause * 2, 1.0)


class DuckDbGraphStore:
    def __init__(
        self, path: Path | str = ":memory:", *, wait_seconds: float = WAIT_SECONDS
    ) -> None:
        self.con = _connect(str(path), wait_seconds)
        self.con.execute(_SCHEMA)

    def save(self, key: MapKey, code_map: CodeMap) -> None:
        mid = map_id(key)
        self.con.execute("BEGIN")
        try:
            self._delete(mid)
            self.con.execute(
                "INSERT INTO maps VALUES (?, ?, ?, ?, ?)",
                [mid, key.repo, key.commit, key.schema_version, list(key.adapters)],
            )
            self._insert("nodes", mid, _NODE_COLS, [_row(n, _NODE_COLS) for n in code_map.nodes])
            self._insert("edges", mid, _EDGE_COLS, [_row(e, _EDGE_COLS) for e in code_map.edges])
            self._insert(
                "entry_points",
                mid,
                _ENTRY_COLS,
                [_row(p, _ENTRY_COLS) for p in code_map.entry_points],
            )
            self.con.execute("COMMIT")
        except Exception:
            self.con.execute("ROLLBACK")
            raise

    def load(self, key: MapKey) -> CodeMap | None:
        mid = map_id(key)
        if not self.has(key):
            return None
        nodes = [
            Node(r[0], NodeKind(r[1]), r[2], r[3], r[4], r[5], r[6], ClassShape(r[7]))
            for r in self._select("nodes", mid, _NODE_COLS)
        ]
        edges = [
            Edge(
                r[0],
                r[1],
                EdgeKind(r[2]),
                EdgeStatus(r[3]),
                r[4],
                r[5],
                r[6],
                Origin(r[7]),
                Confidence(r[8]) if r[8] is not None else None,
                r[9],
                tuple(r[10]) if r[10] else None,
                r[11],
            )
            for r in self._select("edges", mid, _EDGE_COLS)
        ]
        entries = [EntryPoint(*r) for r in self._select("entry_points", mid, _ENTRY_COLS)]
        return CodeMap(nodes=nodes, edges=edges, entry_points=entries)

    def has(self, key: MapKey) -> bool:
        row = self.con.execute("SELECT 1 FROM maps WHERE map_id = ?", [map_id(key)]).fetchone()
        return row is not None

    def reach(
        self,
        key: MapKey,
        entries: Iterable[str],
        kinds: frozenset[EdgeKind],
        *,
        max_depth: int | None = None,
    ) -> dict[str, int]:
        if not self.has(key):
            raise KeyError(key)
        mid = map_id(key)
        seeds = sorted(set(entries))
        if not seeds:
            return {}
        # USING KEY で点ごとに 1 行だけ持つ。幅優先なので、初めて届いた深さが最短になる
        rows = self.con.execute(
            """
            WITH RECURSIVE walk(node, depth) USING KEY (node) AS (
                SELECT unnest(?::VARCHAR[]), 0
                UNION
                SELECT e.dst, any_value(w.depth) + 1
                FROM walk w JOIN edges e ON e.map_id = ? AND e.src = w.node
                WHERE e.dst IS NOT NULL AND list_contains(?::VARCHAR[], e.kind)
                  AND (?::INTEGER IS NULL OR w.depth < ?::INTEGER)
                  AND NOT EXISTS (SELECT 1 FROM recurring.walk r WHERE r.node = e.dst)
                GROUP BY e.dst
            )
            SELECT node, depth FROM walk
            """,
            [seeds, mid, sorted(str(k) for k in kinds), max_depth, max_depth],
        ).fetchall()
        return {r[0]: r[1] for r in rows}

    def readings(self, record_id: str) -> Readings | None:
        row = self.con.execute(
            "SELECT repo, current_json, previous_json FROM readings WHERE id = ?", [record_id]
        ).fetchone()
        if row is None:
            return None
        return Readings(
            row[0],
            Reading(**json.loads(row[1])),
            Reading(**json.loads(row[2])) if row[2] is not None else None,
        )

    def remember(self, record: SourceRecord, files: dict[str, str] | None = None) -> None:
        """地図の公開と二版の更新は一緒に確定する（ADR 0087）。"""
        self.con.execute("BEGIN")
        try:
            self._write_source(record)
            if files is None:
                self.con.execute("DELETE FROM readings WHERE id = ?", [record.id])
            else:
                self._write_reading(record, files)
            self.con.execute("COMMIT")
        except Exception:
            self.con.execute("ROLLBACK")
            raise

    def _write_reading(self, record: SourceRecord, files: dict[str, str]) -> None:
        repo = record.key.repo
        reading = Reading(record.origin.commit, record.key.commit, files)
        old = self.readings(record.id)
        pair = old.advance(reading) if old and old.repo == repo else Readings(repo, reading)
        if pair is old:
            return
        self.con.execute(
            "INSERT OR REPLACE INTO readings VALUES (?, ?, ?, ?)",
            [
                record.id,
                repo,
                json.dumps(asdict(pair.current)),
                json.dumps(asdict(pair.previous)) if pair.previous else None,
            ],
        )

    def _write_source(self, record: SourceRecord) -> None:
        o, k = record.origin, record.key
        self.con.execute(
            "INSERT OR REPLACE INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                record.id,
                record.root,
                o.kind,
                o.source,
                o.ref,
                o.commit,
                json.dumps(o.excluded, ensure_ascii=False),
                json.dumps(o.samples, ensure_ascii=False),
                k.repo,
                k.commit,
                k.schema_version,
                list(k.adapters),
                json.dumps(record.summary, ensure_ascii=False),
                record.updated_at,
            ],
        )

    def record(self, record_id: str) -> SourceRecord | None:
        rows = self.con.execute(f"{_SOURCES} WHERE id = ?", [record_id]).fetchall()
        return _source(rows[0]) if rows else None

    def records(self) -> list[SourceRecord]:
        rows = self.con.execute(f"{_SOURCES} ORDER BY updated_at DESC, id DESC").fetchall()
        return [_source(r) for r in rows]

    def forget(self, record_id: str) -> SourceRecord | None:
        rec = self.record(record_id)
        if rec is None:
            return None
        self.con.execute("BEGIN")
        try:
            self.con.execute("DELETE FROM sources WHERE id = ?", [record_id])
            self.con.execute("DELETE FROM readings WHERE id = ?", [record_id])
            self.con.execute("DELETE FROM progress WHERE map_id = ?", [record_id])
            rest = self.records()
            if not any(r.key.repo == rec.key.repo for r in rest):
                rows = self.con.execute(
                    "SELECT map_id FROM maps WHERE repo = ?", [rec.key.repo]
                ).fetchall()
                mids = [str(r[0]) for r in rows]
            elif not any(r.key == rec.key for r in rest):
                mids = [map_id(rec.key)]
            else:
                mids = []
            for mid in mids:
                self._delete(mid)
            self.con.execute("COMMIT")
        except Exception:
            self.con.execute("ROLLBACK")
            raise
        return rec

    def put_progress(self, map_id: str, key: str, value: Any, updated_at: str) -> None:
        self.con.execute(
            "INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?)",
            [map_id, key, json.dumps(value, ensure_ascii=False), updated_at],
        )

    def progress(self, map_id: str) -> dict[str, tuple[Any, str]]:
        rows = self.con.execute(
            "SELECT key, value, updated_at FROM progress WHERE map_id = ? ORDER BY key", [map_id]
        ).fetchall()
        return {r[0]: (json.loads(r[1]), r[2]) for r in rows}

    def delete_progress(self, map_id: str, key: str) -> None:
        self.con.execute("DELETE FROM progress WHERE map_id = ? AND key = ?", [map_id, key])

    def close(self) -> None:
        self.con.close()

    def _delete(self, mid: str) -> None:
        for table in (*_TABLES, "maps"):
            self.con.execute(f"DELETE FROM {table} WHERE map_id = ?", [mid])

    def _insert(self, table: str, mid: str, cols: list[str], rows: list[list[Any]]) -> None:
        if not rows:
            return
        data = {c: [r[i] for r in rows] for i, c in enumerate(cols)}
        arrow = pa.table({"map_id": [mid] * len(rows), **data})
        self.con.register("incoming", arrow)
        try:
            names = ", ".join(["map_id", *cols])
            self.con.execute(f"INSERT INTO {table} ({names}) SELECT {names} FROM incoming")
        finally:
            self.con.unregister("incoming")

    def _select(self, table: str, mid: str, cols: list[str]) -> list[tuple[Any, ...]]:
        names = ", ".join(cols)
        sql = f"SELECT {names} FROM {table} WHERE map_id = ?"
        return self.con.execute(sql, [mid]).fetchall()


_SOURCES = (
    "SELECT id, root, kind, source, ref, commit_id, excluded, samples, repo, map_commit,"
    " schema_version, adapters, summary, updated_at FROM sources"
)


def _source(r: tuple[Any, ...]) -> SourceRecord:
    return SourceRecord(
        id=r[0],
        root=r[1],
        origin=SourceOrigin(
            kind=r[2],
            source=r[3],
            ref=r[4],
            commit=r[5],
            excluded=json.loads(r[6]),
            samples=json.loads(r[7]),
        ),
        key=MapKey(repo=r[8], commit=r[9], schema_version=r[10], adapters=tuple(r[11])),
        summary=json.loads(r[12]),
        updated_at=r[13],
    )


def _row(obj: object, cols: list[str]) -> list[Any]:
    out: list[Any] = []
    for c in cols:
        v = getattr(obj, c)
        out.append(str(v) if v is not None and isinstance(v, str) else v)
    return out

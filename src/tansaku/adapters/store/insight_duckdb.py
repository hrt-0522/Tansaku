"""解説の置き場（DuckDB。ADR 0044）。地図と同じファイルに表を足す。

ファイルは 1 つのプロセスしか開けないので、使うたびに開いて閉じる（ほかが持つ間は待つ。Issue #90）。
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb

from tansaku.adapters.store.duckdb_store import WAIT_SECONDS, _connect

_SCHEMA = """
CREATE TABLE IF NOT EXISTS insights (
    kind VARCHAR, key VARCHAR, digest VARCHAR, payload VARCHAR,
    PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS source_consent (repo VARCHAR PRIMARY KEY, allow BOOLEAN);
"""

_VIEWS = """
-- AI の解説を表の形で読むビュー（Issue #208・ADR 0054）。正本は insights.payload の JSON。
CREATE OR REPLACE VIEW insight_chapters AS
SELECT split_part(key, chr(0), 1) AS repo,
       replace(split_part(key, chr(0), 2), 'chapter:', '') AS entry,
       payload->>'$.title' AS title, payload->>'$.intro' AS intro, payload->>'$.access' AS access,
       payload->>'$.flow' AS flow,
       CAST(coalesce(json_array_length(payload, '$.unverified'), 0) AS INTEGER) AS unverified,
       payload->>'$.origin' AS origin
FROM insights WHERE kind = 'chapter';
CREATE OR REPLACE VIEW insight_chapter_steps AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo,
           regexp_replace(replace(split_part(key, chr(0), 2), 'chapter:', ''), '#[0-9]+$', '')
               AS entry,
           json_extract(payload, '$.steps[*]') AS items
    FROM insights WHERE kind IN ('chapter', 'chapter_more')
), y AS (SELECT repo, entry, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, entry, n, CAST(j->>'$.step' AS INTEGER) AS step, j->>'$.node_id' AS node_id,
       j->>'$.summary' AS summary, j->>'$.what' AS what, j->>'$.why' AS why, j->>'$.tip' AS tip
FROM y;
CREATE OR REPLACE VIEW insight_chapter_terms AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, replace(split_part(key, chr(0), 2), 'chapter:', '') AS entry, json_extract(payload, '$.prerequisites[*]') AS items
    FROM insights WHERE kind = 'chapter'
), y AS (SELECT repo, entry, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, entry, n, j->>'$.term' AS term, j->>'$.explain' AS explain FROM y;
CREATE OR REPLACE VIEW insight_chapter_pitfalls AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, replace(split_part(key, chr(0), 2), 'chapter:', '') AS entry, json_extract_string(payload, '$.pitfalls[*]') AS items
    FROM insights WHERE kind = 'chapter'
), y AS (SELECT repo, entry, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, entry, n, j AS text FROM y;
CREATE OR REPLACE VIEW insight_chapter_questions AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, replace(split_part(key, chr(0), 2), 'chapter:', '') AS entry, json_extract(payload, '$.questions[*]') AS items
    FROM insights WHERE kind = 'chapter'
), y AS (SELECT repo, entry, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, entry, n, j->>'$.q' AS q, j->>'$.a' AS a FROM y;
CREATE OR REPLACE VIEW insight_book AS
SELECT split_part(key, chr(0), 1) AS repo,
       payload->>'$.product.purpose' AS purpose, payload->>'$.product.problem' AS problem,
       payload->>'$.product.users' AS users, payload->>'$.design.idea' AS idea,
       payload->>'$.design.journey' AS journey, payload->>'$.design.where_to_add' AS where_to_add
FROM insights WHERE kind = 'book';
CREATE OR REPLACE VIEW insight_use_cases AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, json_extract(payload, '$.use_cases[*]') AS items
    FROM insights WHERE kind = 'book'
), y AS (SELECT repo, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, n, j->>'$.title' AS title, j->>'$.story' AS story, j->>'$.entry' AS entry FROM y;
CREATE OR REPLACE VIEW insight_glossary AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, json_extract(payload, '$.glossary[*]') AS items
    FROM insights WHERE kind = 'book'
), y AS (SELECT repo, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, n, j->>'$.term' AS term, j->>'$.meaning' AS meaning FROM y;
CREATE OR REPLACE VIEW insight_stack AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, json_extract(payload, '$.stack[*]') AS items
    FROM insights WHERE kind = 'book'
), y AS (SELECT repo, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, n, j->>'$.name' AS name, j->>'$.role' AS role FROM y;
CREATE OR REPLACE VIEW insight_data AS
WITH x AS (
    SELECT split_part(key, chr(0), 1) AS repo, json_extract(payload, '$.data[*]') AS items
    FROM insights WHERE kind = 'book'
), y AS (SELECT repo, generate_subscripts(items, 1) AS n, unnest(items) AS j FROM x)
SELECT repo, n, j->>'$.class' AS "class", j->>'$.represents' AS represents, j->>'$.fields' AS fields, j->>'$.lifecycle' AS lifecycle FROM y;
CREATE OR REPLACE VIEW insight_modules AS
SELECT split_part(key, chr(0), 1) AS repo, payload->>'$.insight.module' AS module,
       payload->>'$.insight.role' AS role, payload->>'$.insight.detail' AS detail,
       payload->>'$.insight.layer' AS layer
FROM insights WHERE kind = 'module';
CREATE OR REPLACE VIEW insight_overview AS
SELECT split_part(key, chr(0), 1) AS repo, payload->>'$.overview.purpose' AS purpose,
       payload->>'$.overview.how_to_read' AS how_to_read
FROM insights WHERE kind = 'overview';
"""


class DuckDbInsightStore:
    """解説の置き場。読むときは、ファイルが変わっていなければ覚えた中身から答える（Issue #218）。

    ファイルは使うたびに開いて閉じる（ほかのプロセスも使えるように。ADR 0044）。開くのに
    1 回 20 ミリ秒ほどかかり、章を 1 つ開くと 100 回ほど読むので、全部を 1 回で読んで覚える。
    ほかのプロセスが書いたら、ファイルの更新時刻と大きさが変わるので読み直す。
    """

    def __init__(self, path: Path | str, *, wait_seconds: float = WAIT_SECONDS) -> None:
        self.path = str(path)
        self.wait_seconds = wait_seconds
        self._lock = threading.Lock()
        self._stamp: tuple[Any, ...] | None = None
        self._rows: dict[tuple[str, str], tuple[str, str]] = {}  # (種類, 鍵) → (指紋, 中身の JSON)
        self._consents: dict[str, bool] = {}
        with self._open() as con:
            con.execute(_VIEWS)  # 表の形で読むビューは、開くたびでなく最初に 1 回だけ作り直す

    def _file_stamp(self) -> tuple[Any, ...]:
        out: list[Any] = []
        for p in (self.path, self.path + ".wal"):
            try:
                st = os.stat(p)
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def _fresh(self) -> None:
        """ファイルが変わっていたら、解説と許可を全部読み直す。呼ぶ側が _lock を持つ。"""
        stamp = self._file_stamp()
        if stamp == self._stamp:
            return
        with self._open() as con:
            rows = con.execute("SELECT kind, key, digest, payload FROM insights").fetchall()
            consents = con.execute("SELECT repo, allow FROM source_consent").fetchall()
        self._rows = {(k, key): (d, p) for k, key, d, p in rows}
        self._consents = {r: bool(a) for r, a in consents}
        self._stamp = self._file_stamp()

    def _wrote(self) -> None:
        self._stamp = None  # 次に読むときに読み直す

    @contextmanager
    def _open(self) -> Iterator[duckdb.DuckDBPyConnection]:
        con = _connect(self.path, self.wait_seconds)
        try:
            con.execute(_SCHEMA)
            yield con
        finally:
            con.close()

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None:
        with self._lock:
            self._fresh()
            row = self._rows.get((kind, key))
        return json.loads(row[1]) if row is not None and row[0] == digest else None

    def prune(self, kind: str, repo: str, keep: set[str]) -> int:
        with self._lock, self._open() as con:
            self._wrote()
            keys = [
                r[0]
                for r in con.execute(
                    "SELECT key FROM insights WHERE kind = ? AND starts_with(key, ?)",
                    [kind, repo + "\0"],
                ).fetchall()
            ]
            gone = [k for k in keys if k not in keep]
            for k in gone:
                con.execute("DELETE FROM insights WHERE kind = ? AND key = ?", [kind, k])
        return len(gone)

    def latest(self, kind: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            self._fresh()
            row = self._rows.get((kind, key))
        return json.loads(row[1]) if row is not None else None

    def has(self, kind: str, key: str) -> bool:
        with self._lock:
            self._fresh()
            return (kind, key) in self._rows

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None:
        text = json.dumps(payload, ensure_ascii=False)
        with self._lock, self._open() as con:
            self._wrote()
            con.execute(
                "INSERT OR REPLACE INTO insights VALUES (?, ?, ?, ?)", [kind, key, digest, text]
            )

    def consent(self, repo: str) -> bool | None:
        with self._lock:
            self._fresh()
            return self._consents.get(repo)

    def set_consent(self, repo: str, allow: bool) -> None:
        with self._lock, self._open() as con:
            self._wrote()
            con.execute("INSERT OR REPLACE INTO source_consent VALUES (?, ?)", [repo, allow])

    def forget_repo(self, repo: str) -> None:
        """鍵の頭が「repo\\0」の解説と、そのリポジトリの許可を消す（Issue #190）。"""
        with self._lock, self._open() as con:
            self._wrote()
            con.execute("DELETE FROM insights WHERE starts_with(key, ?)", [repo + "\0"])
            con.execute("DELETE FROM source_consent WHERE repo = ?", [repo])

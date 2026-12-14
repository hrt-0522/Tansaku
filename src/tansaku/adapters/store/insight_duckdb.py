"""解説の置き場（DuckDB。ADR 0044）。地図と同じファイルに表を足す。

ファイルは 1 つのプロセスしか開けないので、使うたびに開いて閉じる（ほかが持つ間は待つ。Issue #90）。
"""

from __future__ import annotations

import json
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
           replace(split_part(key, chr(0), 2), 'chapter:', '') AS entry,
           json_extract(payload, '$.steps[*]') AS items
    FROM insights WHERE kind = 'chapter'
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
    def __init__(self, path: Path | str, *, wait_seconds: float = WAIT_SECONDS) -> None:
        self.path = str(path)
        self.wait_seconds = wait_seconds
        with self._open() as con:
            con.execute(_VIEWS)  # 表の形で読むビューは、開くたびでなく最初に 1 回だけ作り直す

    @contextmanager
    def _open(self) -> Iterator[duckdb.DuckDBPyConnection]:
        con = _connect(self.path, self.wait_seconds)
        try:
            con.execute(_SCHEMA)
            yield con
        finally:
            con.close()

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None:
        with self._open() as con:
            row = con.execute(
                "SELECT payload FROM insights WHERE kind = ? AND key = ? AND digest = ?",
                [kind, key, digest],
            ).fetchone()
        return json.loads(row[0]) if row else None

    def prune(self, kind: str, repo: str, keep: set[str]) -> int:
        with self._open() as con:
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

    def has(self, kind: str, key: str) -> bool:
        with self._open() as con:
            row = con.execute(
                "SELECT 1 FROM insights WHERE kind = ? AND key = ?", [kind, key]
            ).fetchone()
        return row is not None

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None:
        text = json.dumps(payload, ensure_ascii=False)
        with self._open() as con:
            con.execute(
                "INSERT OR REPLACE INTO insights VALUES (?, ?, ?, ?)", [kind, key, digest, text]
            )

    def consent(self, repo: str) -> bool | None:
        with self._open() as con:
            row = con.execute("SELECT allow FROM source_consent WHERE repo = ?", [repo]).fetchone()
        return bool(row[0]) if row else None

    def set_consent(self, repo: str, allow: bool) -> None:
        with self._open() as con:
            con.execute("INSERT OR REPLACE INTO source_consent VALUES (?, ?)", [repo, allow])

    def forget_repo(self, repo: str) -> None:
        """鍵の頭が「repo\\0」の解説と、そのリポジトリの許可を消す（Issue #190）。"""
        with self._open() as con:
            con.execute("DELETE FROM insights WHERE starts_with(key, ?)", [repo + "\0"])
            con.execute("DELETE FROM source_consent WHERE repo = ?", [repo])

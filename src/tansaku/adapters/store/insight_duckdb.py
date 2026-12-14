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


class DuckDbInsightStore:
    def __init__(self, path: Path | str, *, wait_seconds: float = WAIT_SECONDS) -> None:
        self.path = str(path)
        self.wait_seconds = wait_seconds
        with self._open():
            pass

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

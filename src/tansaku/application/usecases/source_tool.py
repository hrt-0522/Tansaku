"""ソースの本文を読む道具（read_source）。リポジトリごとの送信許可があるときだけ LLM に渡す。

設計読み役（ADR 0044）・チャット（Issue #263）で同じものを使う。
- 地図にあるファイルだけ。1 回 READ_LINES 行まで、回数は ReadBudget まで
- 行の頭に番号を付けて返す（答えで `path:行` を挙げられるように）
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from tansaku.application.ports import ToolSpec
from tansaku.domain.map import CodeMap

READ_LINES = 200  # read_source の 1 回の上限
READ_BUDGET = 6  # 1 回の頼みで read_source を使える回数

FUNC_LINES = 60  # 頼むときに入れる関数・クラスの本文の行
LINE_NO = re.compile(r"(?m)^\d+\|")

Reader = Callable[[str], str]


def read_readme(
    read: Reader | None, limit: int, *, missing: tuple[type[Exception], ...] = (OSError,)
) -> str | None:
    """最初に読めた README の先頭を返す。空でも次の候補には進まない。"""
    if read is None:
        return None
    for name in ("README.md", "README.rst", "README.txt", "README"):
        try:
            return "\n".join(read(name).splitlines()[:limit])
        except missing:
            continue
    return None


def numbered(lines: list[str], start: int) -> str:
    return "\n".join(f"{start + i}|{t}" for i, t in enumerate(lines))


def source_lines(
    read: Reader | None, path: str, start: int, end: int, limit: int = FUNC_LINES
) -> str | None:
    if read is None:
        return None
    try:
        text = read(path)
    except (OSError, KeyError):
        return None
    lines = text.splitlines()[start - 1 : min(end, start - 1 + limit)]
    return numbered(lines, start)


@dataclass
class ReadBudget:
    left: int


def read_source_tool(code_map: CodeMap, read: Reader, budget: ReadBudget) -> ToolSpec:
    """地図にあるファイルの行を返す道具。1 回 READ_LINES 行まで、回数は budget まで。"""
    files = {n.path for n in code_map.nodes}

    def run(a: dict[str, Any]) -> dict[str, Any]:
        f = str(a.get("file", ""))
        if f not in files:
            return {"error": f"地図に無いファイル：{f}"}
        if budget.left <= 0:
            return {"error": "read_source を使える回数を使い切りました。材料から書いてください"}
        budget.left -= 1
        lines = read(f).splitlines()
        start = max(1, int(a.get("start", 1) or 1))
        end = min(
            len(lines), int(a.get("end", start + READ_LINES - 1) or 0), start + READ_LINES - 1
        )
        return {
            "file": f,
            "total": len(lines),
            "lines": numbered(lines[start - 1 : end], start).split("\n"),
        }

    s = {"type": "string"}
    i = {"type": "integer"}
    return ToolSpec(
        "read_source",
        f"地図にあるファイルの行を読む（1 回 {READ_LINES} 行まで。行の頭に番号）",
        {"type": "object", "properties": {"file": s, "start": i, "end": i}, "required": ["file"]},
        run,
    )

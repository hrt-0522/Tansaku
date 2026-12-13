"""監査役のユースケース：抜けの検査（どの入口からも届かない関数）。LLM は使わない。"""

from __future__ import annotations

from tansaku.domain.audit import Unreached
from tansaku.domain.map import CodeMap
from tansaku.languages.python import coverage


def unreachable_functions(code_map: CodeMap) -> list[Unreached]:
    return coverage.unreachable_functions(code_map)

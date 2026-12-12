"""監査役のユースケース：抜けの検査（どの入口からも届かない関数）。LLM は使わない。"""

from __future__ import annotations

from code_reading_assistant.domain.audit import Unreached
from code_reading_assistant.domain.map import CodeMap
from code_reading_assistant.languages.python import coverage


def unreachable_functions(code_map: CodeMap) -> list[Unreached]:
    return coverage.unreachable_functions(code_map)

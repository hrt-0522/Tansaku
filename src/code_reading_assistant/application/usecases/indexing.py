"""索引役のユースケース：読む → 型を教える → 結ぶ → 入口を見つける → 地図の決まりを確かめる。

道具（読む役・フレームワーク）は口の後ろにある。組み立てるのは入口（entrypoints）。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from code_reading_assistant.application.ports import FrameworkAdapter, SourceParser
from code_reading_assistant.domain.map import CodeMap, check_map
from code_reading_assistant.languages.python.resolver import Resolver


class InvalidMapError(ValueError):
    """地図の決まりに外れた。残さない。"""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("地図の決まりに外れた：" + "；".join(errors[:20]))
        self.errors = errors


def index_repository(
    root: Path, parser: SourceParser, frameworks: Sequence[FrameworkAdapter]
) -> CodeMap:
    facts = parser.parse(root)
    resolver = Resolver.build(facts)
    for fw in frameworks:
        fw.prepare(facts, resolver)  # 結ぶ前に、フレームワークが分かる型を教える
    code_map = resolver.build_graph()
    for fw in frameworks:
        entries, edges = fw.detect(facts, resolver)
        code_map.entry_points += entries
        code_map.edges += edges
    errors = check_map(code_map)
    if errors:
        raise InvalidMapError(errors)
    return code_map

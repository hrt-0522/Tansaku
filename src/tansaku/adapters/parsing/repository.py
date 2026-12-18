"""言語ごとに解析した事実をまとめる。"""

from pathlib import Path

from tansaku.adapters.parsing.go import parse_go
from tansaku.adapters.parsing.rust import parse_rust
from tansaku.adapters.parsing.treesitter_python import TreeSitterParser
from tansaku.adapters.parsing.typescript import parse_typescript
from tansaku.application.ports import ParsedSources


class RepositoryParser:
    def parse(self, root: Path) -> ParsedSources:
        return ParsedSources(
            TreeSitterParser().parse(root), parse_typescript(root), parse_go(root), parse_rust(root)
        )

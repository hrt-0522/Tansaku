"""Python の名前の根からモジュール名を決める。"""

from pathlib import Path

import pytest

from tansaku.adapters.parsing.treesitter_python import module_name


@pytest.mark.parametrize(
    ("path", "name", "is_package"),
    [
        ("src.py", "src", False),
        ("src/src.py", "src", False),
        ("src/pkg/mod.py", "pkg.mod", False),
        ("pkg/src.py", "pkg.src", False),
        ("pkg/__init__.py", "pkg", True),
        ("src/pkg/__init__.py", "pkg", True),
        ("src/__init__.py", "__root__", True),
    ],
)
def test_module_name(path: str, name: str, is_package: bool) -> None:
    assert module_name(Path(path)) == (name, is_package)

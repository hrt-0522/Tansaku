"""層の形（docs/architecture/layers.md・folders.md）が骨組みにあるかを確かめる。"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

LAYERS = [
    "tansaku.domain",
    "tansaku.languages",
    "tansaku.languages.python",
    "tansaku.application",
    "tansaku.application.ports",
    "tansaku.application.usecases",
    "tansaku.adapters",
    "tansaku.adapters.source",
    "tansaku.adapters.parsing",
    "tansaku.adapters.frameworks",
    "tansaku.adapters.store",
    "tansaku.adapters.llm",
    "tansaku.entrypoints",
    "tansaku.entrypoints.server",
    "tansaku.entrypoints.cli",
    "tansaku.entrypoints.mcp",
]

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", LAYERS)
def test_層のパッケージがある(name: str) -> None:
    importlib.import_module(name)


@pytest.mark.smoke
def test_層の向きの決まりを守っている() -> None:
    lint_imports = Path(sys.executable).with_name("lint-imports")
    result = subprocess.run(
        [str(lint_imports), "--config", str(ROOT / "pyproject.toml")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "4 kept, 0 broken" in result.stdout

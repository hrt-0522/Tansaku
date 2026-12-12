"""層の形（docs/architecture/layers.md・folders.md）が骨組みにあるかを確かめる。"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

LAYERS = [
    "code_reading_assistant.domain",
    "code_reading_assistant.languages",
    "code_reading_assistant.languages.python",
    "code_reading_assistant.application",
    "code_reading_assistant.application.ports",
    "code_reading_assistant.application.usecases",
    "code_reading_assistant.adapters",
    "code_reading_assistant.adapters.source",
    "code_reading_assistant.adapters.parsing",
    "code_reading_assistant.adapters.frameworks",
    "code_reading_assistant.adapters.store",
    "code_reading_assistant.adapters.llm",
    "code_reading_assistant.entrypoints",
    "code_reading_assistant.entrypoints.server",
    "code_reading_assistant.entrypoints.cli",
    "code_reading_assistant.entrypoints.mcp",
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

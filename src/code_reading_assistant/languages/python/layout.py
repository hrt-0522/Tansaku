"""リポジトリの形の決まり（読まないフォルダ・プロジェクトの印・名前の前置き）。

読む役とフレームワークのアダプターが使う。
"""

from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    "site-packages",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}

PROJECT_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg")


def project_prefix(root: Path, project_dir: Path) -> str:
    """モジュールの名前の前に付ける、プロジェクトの場所（ADR 0025）。点を含めない。

    例：`spikes/graph_index/`。根そのもののプロジェクトは、根のフォルダの名前を使う。
    """
    rel = project_dir.relative_to(root).as_posix()
    name = root.resolve().name if rel == "." else rel
    return name.replace(".", "_") + "/"


def split_prefix(module: str) -> tuple[str, str]:
    """`a/tests.test_x` を (`a/`, `tests.test_x`) に分ける。前置きが無ければ空。"""
    head, sep, tail = module.rpartition("/")
    return (head + sep, tail) if sep else ("", module)

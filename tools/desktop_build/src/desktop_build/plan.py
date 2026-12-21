"""Desktop の .app を作る手順（ADR 0056）。決まった順番をここで組み、cli が動かす。

1. web：画面（clients/web）を作る。Engine の web/ に入る
2. engine：Engine を PyInstaller でフォルダの形（onedir）にまとめる
3. place-engine：まとめたものを Tauri のフォルダ（src-tauri/engine）に置き換える
4. icons：アイコンが無ければ source.png から作る
5. tauri：Tauri で .app を作る
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

ENGINE_NAME = "tansaku-engine"
APP_NAME = "Tansaku.app"

# 中で動的に読み込むものや、パッケージの中のデータ（Agent SDK の claude・言語の文法・DuckDB の拡張）
COLLECT_ALL = (
    "openai_codex",
    "codex_cli_bin",
    "claude_agent_sdk",
    "tree_sitter_python",
    "tree_sitter_typescript",
    "tree_sitter_go",
    "tree_sitter_rust",
    "tree_sitter",
    "duckdb",
)
COLLECT_SUBMODULES = ("keyring", "uvicorn")
COPY_METADATA = (
    "openai-codex",
    "openai-codex-cli-bin",
    "claude-agent-sdk",
    "fastapi",
    "uvicorn",
    "keyring",
)


@dataclass(frozen=True)
class Step:
    name: str
    cwd: Path
    argv: list[str]
    env: dict[str, str] = field(default_factory=dict)


def desktop_dir(root: Path) -> Path:
    return root / "clients" / "desktop" / "src-tauri"


def engine_dir(root: Path) -> Path:
    return desktop_dir(root) / "engine"


def app_path(root: Path) -> Path:
    return desktop_dir(root) / "target" / "release" / "bundle" / "macos" / APP_NAME


def _engine_step(root: Path) -> Step:
    work = root / "build" / "desktop"
    web = root / "src" / "tansaku" / "entrypoints" / "server" / "web"
    argv = ["uv", "run", "--with", "pyinstaller", "pyinstaller"]
    argv += ["--noconfirm", "--clean", "--onedir", "--name", ENGINE_NAME]
    argv += ["--distpath", str(work / "dist"), "--workpath", str(work / "work")]
    argv += ["--specpath", str(work)]
    argv += ["--additional-hooks-dir", str(root / "tools" / "desktop_build" / "hooks")]
    for pkg in ("mypy", "pytest", "_pytest"):
        argv += ["--exclude-module", pkg]
    if sys.platform == "darwin":
        # pyarrow.fs が任意で読む S3 拡張だけを外し、共有ライブラリは依存解析に任せる。
        argv += ["--exclude-module", "pyarrow._s3fs"]
    for pkg in COLLECT_ALL:
        argv += ["--collect-all", pkg]
    for pkg in COLLECT_SUBMODULES:
        argv += ["--collect-submodules", pkg]
    for dist in COPY_METADATA:
        argv += ["--copy-metadata", dist]
    argv += ["--add-data", f"{web}:tansaku/entrypoints/server/web"]
    argv += ["--add-data", f"{root / 'tools/desktop_build/Apache-2.0.txt'}:licenses/codex"]
    argv += [str(root / "tools" / "desktop_build" / "engine_entry.py")]
    return Step("engine", root, argv)


def build_plan(root: Path, *, have_icons: bool) -> list[Step]:
    dist = root / "build" / "desktop" / "dist" / ENGINE_NAME
    dest = engine_dir(root)
    steps = [
        Step(
            "web",
            root / "clients" / "web",
            ["sh", "-c", "npm ci --no-audit --no-fund && npm run build"],
        ),
        _engine_step(root),
        Step("place-engine", root, ["sh", "-c", f"rm -rf '{dest}' && cp -R '{dist}' '{dest}'"]),
    ]
    if not have_icons:
        steps.append(
            Step("icons", desktop_dir(root), ["cargo", "tauri", "icon", "icons/source.png"])
        )
    steps.append(Step("tauri", desktop_dir(root), ["cargo", "tauri", "build", "--bundles", "app"]))
    return steps


def check_plan(root: Path) -> list[Step]:
    """まとめた Engine を一時の置き場で起こす（check.py が ready と health を確かめる）。"""
    exe = engine_dir(root) / ENGINE_NAME
    return [Step("check", root, [str(exe), "engine", "--watch-stdin"])]


def install_plan(root: Path, apps: Path) -> list[Step]:
    target = apps / APP_NAME
    return [
        Step("remove-old", root, ["rm", "-rf", str(target)]),
        Step("copy", root, ["ditto", str(app_path(root)), str(target)]),
    ]

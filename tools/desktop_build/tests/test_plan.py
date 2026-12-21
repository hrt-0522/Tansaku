"""Desktop の .app を作る手順の順番と中身（ADR 0056）。"""

import runpy
from pathlib import Path

from desktop_build.plan import ENGINE_NAME, build_plan, check_plan, install_plan

ROOT = Path("/repo")


def _names(steps: list) -> list[str]:  # type: ignore[type-arg]
    return [s.name for s in steps]


def test_画面_Engine_置き換え_アイコン_Tauri_の順() -> None:
    steps = build_plan(ROOT, have_icons=False)
    assert _names(steps) == ["web", "engine", "place-engine", "icons", "tauri"]


def test_アイコンがあれば作り直さない() -> None:
    assert "icons" not in _names(build_plan(ROOT, have_icons=True))


def test_画面は_clients_web_で作る() -> None:
    web = build_plan(ROOT, have_icons=True)[0]
    assert web.cwd == ROOT / "clients/web"
    assert web.argv == ["sh", "-c", "npm ci --no-audit --no-fund && npm run build"]


def test_Engine_は_PyInstaller_のフォルダの形で_要るものを入れてまとめる() -> None:
    engine = build_plan(ROOT, have_icons=True)[1]
    a = engine.argv
    assert a[:4] == ["uv", "run", "--with", "pyinstaller"]
    assert "--onedir" in a and "--onefile" not in a
    assert a[a.index("--name") + 1] == ENGINE_NAME
    for pkg in (
        "claude_agent_sdk",
        "tree_sitter_python",
        "tree_sitter_typescript",
        "tree_sitter_go",
        "tree_sitter_rust",
        "duckdb",
    ):
        assert pkg in [a[i + 1] for i, x in enumerate(a) if x == "--collect-all"]
    assert "keyring" in [a[i + 1] for i, x in enumerate(a) if x == "--collect-submodules"]
    web = str(ROOT / "src/tansaku/entrypoints/server/web")
    assert f"{web}:tansaku/entrypoints/server/web" in a
    assert a[-1] == str(ROOT / "tools/desktop_build/engine_entry.py")
    assert engine.cwd == ROOT


def test_まとめた_Engine_を_Tauri_のフォルダに置き換える() -> None:
    place = build_plan(ROOT, have_icons=True)[2]
    dist = ROOT / "build/desktop/dist" / ENGINE_NAME
    dest = ROOT / "clients/desktop/src-tauri/engine"
    assert place.argv == ["sh", "-c", f"rm -rf '{dest}' && cp -R '{dist}' '{dest}'"]


def test_Tauri_で_app_を作る() -> None:
    tauri = build_plan(ROOT, have_icons=True)[-1]
    assert tauri.cwd == ROOT / "clients/desktop/src-tauri"
    assert tauri.argv == ["cargo", "tauri", "build", "--bundles", "app"]


def test_確かめる手順はまとめた_Engine_を起こす() -> None:
    (step,) = check_plan(ROOT)
    assert step.argv[0] == str(ROOT / "clients/desktop/src-tauri/engine" / ENGINE_NAME)
    assert step.argv[1] == "engine"


def test_入れるときは前のものを消してから_Applications_に写す() -> None:
    app = ROOT / "clients/desktop/src-tauri/target/release/bundle/macos/Tansaku.app"
    steps = install_plan(ROOT, Path("/Applications"))
    assert [s.argv for s in steps] == [
        ["rm", "-rf", "/Applications/Tansaku.app"],
        ["ditto", str(app), "/Applications/Tansaku.app"],
    ]


def test_Engine_に開発用の型検査とテストの道具を入れない() -> None:
    argv = build_plan(ROOT, have_icons=True)[1].argv
    excluded = {argv[i + 1] for i, arg in enumerate(argv) if arg == "--exclude-module"}
    assert {"mypy", "pytest", "_pytest"} <= excluded
    assert not excluded.intersection({"claude_agent_sdk", "duckdb", "tree_sitter_python"})


def test_Engine_は_PyArrow_を全収集しないフックを使う() -> None:
    argv = build_plan(ROOT, have_icons=True)[1].argv
    hooks = Path(argv[argv.index("--additional-hooks-dir") + 1])
    assert hooks == ROOT / "tools/desktop_build/hooks"
    hook = runpy.run_path(str(Path(__file__).parents[1] / "hooks/hook-pyarrow.py"))
    assert hook["hiddenimports"] == ["pyarrow.lib"]
    assert not hook.get("datas") and not hook.get("binaries")
    assert "pyarrow" not in [argv[i + 1] for i, arg in enumerate(argv) if arg == "--exclude-module"]


def test_Codexの公式SDKと固定版とライセンスを入れる() -> None:
    argv = build_plan(ROOT, have_icons=True)[1].argv
    for package in ("openai_codex", "codex_cli_bin", "openai-codex", "openai-codex-cli-bin"):
        assert package in argv
    assert any("Apache-2.0" in arg for arg in argv)


def test_mac版だけPyArrowのS3拡張を収集対象から外す(monkeypatch) -> None:
    dev = {"mypy", "pytest", "_pytest"}
    for platform, expected in (("darwin", dev | {"pyarrow._s3fs"}), ("linux", dev)):
        monkeypatch.setattr("sys.platform", platform)
        argv = build_plan(ROOT, have_icons=True)[1].argv
        excluded = {argv[i + 1] for i, arg in enumerate(argv) if arg == "--exclude-module"}
        assert excluded == expected
        collected = {argv[i + 1] for i, arg in enumerate(argv) if arg == "--collect-all"}
        assert {"claude_agent_sdk", "codex_cli_bin", "openai_codex", "duckdb"} <= collected

import struct
from pathlib import Path

import pytest

from desktop_build.cli import main

ENGINE = Path("Contents/Resources/engine")
INTERNAL = ENGINE / "_internal"


def put(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def app(tmp_path):
    bundle = tmp_path / "Test App.app"
    put(bundle / ENGINE / "tansaku-engine", b"x" * 1048576)
    return bundle


def measure(app):
    return main(["measure", "--arch", "arm64", str(app)])


def test_categories_and_total(app, capsys):
    internal = app / INTERNAL
    put(internal / "claude_agent_sdk/_bundled/claude", b"a" * 1048576)
    put(internal / "codex_cli_bin/bin/codex", b"b" * 1048576)
    put(internal / "codex_cli_bin/bin/rg", b"c" * 524288)
    put(internal / "openai_codex-0.178.0.dist-info/METADATA", b"d" * 524288)
    put(internal / "tansaku/entrypoints/server/web/assets/app.js", b"e" * 524288)
    put(internal / "pyarrow/lib.so", b"f" * 524288)
    put(app / "Contents/MacOS/tansaku", b"g" * 524288)
    put(app.with_suffix(".zip"), b"h" * 1048576)
    assert measure(app) == 0
    lines = capsys.readouterr().out.splitlines()
    for label, size in [
        ("Claude", 1),
        ("Codex", 2),
        ("Engine・依存", 1.5),
        ("Web", 0.5),
        ("その他", 0.5),
        ("展開合計", 5.5),
    ]:
        assert f"{label} {size:.2f} MiB" in lines


def test_links_and_copies(app, capsys):
    exe = app / ENGINE / "tansaku-engine"
    (app / "hard").hardlink_to(exe)
    (app / "alias").symlink_to(exe)
    (app / "loop").symlink_to(app)
    (app / "outside").symlink_to(put(app.parent / "external", exe.read_bytes()))
    put(app / "copy", exe.read_bytes())
    assert measure(app) == 0
    report = capsys.readouterr().out
    assert "展開合計 2.00 MiB" in report
    assert "同一内容 1.00 MiB" in report and "copy" in report
    assert "ハードリンク hard" in report
    for name in ("loop", "alias", "outside"):
        assert f"シンボリックリンク {name}" in report
    assert measure(app) == 0
    assert capsys.readouterr().out == report


def test_macho(app, capsys):
    arm, intel = 0x0100000C, 0x01000007

    def thin(cpu):
        return struct.pack("<8I", 0xFEEDFACF, cpu, 0, 2, 0, 0, 0, 0)

    put(app / "native", thin(arm))
    put(app / "wrong", thin(intel))
    fat = struct.pack(">2I", 0xCAFEBABE, 2)
    fat += struct.pack(">5I", arm, 0, 48, 32, 0)
    fat += struct.pack(">5I", intel, 0, 80, 32, 0)
    put(app / INTERNAL / "lib.dylib", fat + thin(arm) + thin(intel))
    assert measure(app) == 0
    report = capsys.readouterr().out
    assert "Mach-O arm64 native" in report
    assert "対象外 x86_64 wrong" in report
    assert f"対象外 arm64,x86_64 {INTERNAL}/lib.dylib" in report


def test_missing_app(tmp_path, capsys):
    assert measure(tmp_path / "missing.app") == 1
    assert "missing.app" in capsys.readouterr().err


def test_default_release_path(tmp_path, capsys, monkeypatch):
    from desktop_build import cli
    from desktop_build.plan import app_path

    monkeypatch.setattr(cli, "repo_root", lambda: tmp_path)
    app = app_path(tmp_path)
    put(app / INTERNAL / "licenses/codex/Apache-2.0.txt", b"L" * 524288)
    put(app / INTERNAL / "openai_codex/sdk.py", b"P" * 1048576)
    put(app / INTERNAL / "claude_agent_sdk-0.2.193.dist-info/METADATA", b"M" * 524288)
    assert main(["measure", "--arch", "x86_64"]) == 0
    report = capsys.readouterr().out
    assert "Codex 1.50 MiB" in report
    assert "Claude 0.50 MiB" in report
    assert "1.00 MiB Codex Contents/Resources/engine/_internal/openai_codex/sdk.py" in report


def test_empty_bundle_is_not_a_measurement(tmp_path, capsys):
    empty = tmp_path / "Empty.app"
    empty.mkdir()
    assert measure(empty) == 1
    assert not capsys.readouterr().out


def test_reference_subtotals_are_not_added_twice(app, capsys):
    put(app / INTERNAL / "codex_cli_bin/bin/codex", b"a" * 1048576)
    put(app / INTERNAL / "openai_codex/utils.py", b"b" * 524288)
    put(app / INTERNAL / "claude_agent_sdk/_bundled/claude", b"c" * 524288)
    put(app / INTERNAL / "pyarrow/libarrow.dylib", b"d" * 524288)
    put(app / INTERNAL / "libparquet.dylib", b"e" * 524288)
    assert measure(app) == 0
    out = capsys.readouterr().out
    assert "展開合計 4.00 MiB" in out
    assert "内数 codex_cli_bin 1.00 MiB" in out
    assert "内数 claude_agent_sdk 0.50 MiB" in out
    assert "内数 Arrow（名前一致） 1.00 MiB" in out

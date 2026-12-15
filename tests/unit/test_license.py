"""リポジトリに MIT ライセンスが付いていることを確かめる（Issue #272・ADR 0066）。"""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_license_file_is_mit_by_hrt_0522() -> None:
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Copyright (c) 2026 hrt-0522" in text
    assert "@" not in text  # 個人のメールを書かない


def test_python_package_declares_mit() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]


def test_web_client_declares_mit() -> None:
    package = json.loads((ROOT / "clients/web/package.json").read_text(encoding="utf-8"))
    assert package["license"] == "MIT"


def test_desktop_declares_mit() -> None:
    cargo = tomllib.loads(
        (ROOT / "clients/desktop/src-tauri/Cargo.toml").read_text(encoding="utf-8")
    )
    assert cargo["package"]["license"] == "MIT"

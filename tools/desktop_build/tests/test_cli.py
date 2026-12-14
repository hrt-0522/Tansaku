"""desktop-build：秘密の値が入った .app は入れない（Issue #247）。"""

from pathlib import Path

import pytest

from desktop_build import cli
from desktop_build.plan import app_path


def _repo(tmp_path: Path, secret: bool) -> Path:
    root = tmp_path / "repo"
    app = app_path(root)
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_text("<plist/>")
    if secret:
        (app / "Contents" / ".env").write_text("X=1")
    return root


def test_秘密の入った_app_は入れない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "repo_root", lambda: _repo(tmp_path, secret=True))
    ran: list[str] = []
    monkeypatch.setattr(cli, "_run", lambda step: ran.append(step.name))
    assert cli.main(["install", "--apps", str(tmp_path / "Apps")]) == 1
    assert ran == []
    assert "Contents/.env" in capsys.readouterr().err


def test_きれいな_app_は入れる(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "repo_root", lambda: _repo(tmp_path, secret=False))
    ran: list[str] = []
    monkeypatch.setattr(cli, "_run", lambda step: ran.append(step.name))
    assert cli.main(["install", "--apps", str(tmp_path / "Apps")]) == 0
    assert ran == ["remove-old", "copy"]


def test_scan_だけを回せる(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "repo_root", lambda: _repo(tmp_path, secret=True))
    assert cli.main(["scan"]) == 1

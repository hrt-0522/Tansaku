"""Tansaku のコピーを消す（Issue #190）。置き場の workspaces の外は決して消さない。"""

from pathlib import Path

from tansaku.entrypoints.composition import remove_workspace


def test_置き場の中のリポジトリの場所を_まるごと消す(tmp_path: Path) -> None:
    base = tmp_path / "workspaces"
    root = base / "abc123" / "ws" / "demo"
    root.mkdir(parents=True)
    (root / "a.py").write_text("x = 1\n")
    (base / "abc123" / ".used").touch()
    assert remove_workspace(base, root, keep=[]) is True
    assert not (base / "abc123").exists()
    assert base.is_dir()


def test_置き場の外は消さない(tmp_path: Path) -> None:
    base = tmp_path / "workspaces"
    base.mkdir()
    outside = tmp_path / "mine"
    outside.mkdir()
    assert remove_workspace(base, outside, keep=[]) is False
    assert outside.is_dir()
    assert remove_workspace(base, base, keep=[]) is False
    assert base.is_dir()


def test_ほかの記録が同じ場所を使うなら消さない(tmp_path: Path) -> None:
    base = tmp_path / "workspaces"
    root = base / "abc123" / "ws" / "demo"
    root.mkdir(parents=True)
    assert remove_workspace(base, root, keep=[base / "abc123" / "ws" / "demo"]) is False
    assert root.is_dir()


def test_リンクをたどって外を消さない(tmp_path: Path) -> None:
    base = tmp_path / "workspaces"
    base.mkdir()
    outside = tmp_path / "mine"
    outside.mkdir()
    (base / "link").symlink_to(outside, target_is_directory=True)
    assert remove_workspace(base, base / "link" / "x", keep=[]) is False
    assert outside.is_dir()

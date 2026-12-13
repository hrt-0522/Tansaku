"""データの置き場の決め方と、前の置き場からの引っ越し（ADR 0043）。"""

from pathlib import Path

from tansaku.entrypoints.composition import migrate_legacy, resolve_data_dir

HOME = Path("/Users/me")


def test_引数がいちばん先() -> None:
    env = {"TANSAKU_DATA_DIR": "/env"}
    assert resolve_data_dir("/arg", env, Path("/repo"), HOME) == Path("/arg")


def test_次は_TANSAKU_DATA_DIR() -> None:
    env = {"TANSAKU_DATA_DIR": "/env", "TANSAKU_CACHE_DIR": "/old"}
    assert resolve_data_dir(None, env, Path("/repo"), HOME) == Path("/env")


def test_前の_TANSAKU_CACHE_DIR_も受ける() -> None:
    assert resolve_data_dir(None, {"TANSAKU_CACHE_DIR": "/old"}, Path("/repo"), HOME) == Path(
        "/old"
    )


def test_ソースから動かしているならリポジトリの_data() -> None:
    assert resolve_data_dir(None, {}, Path("/repo"), HOME) == Path("/repo/data")


def test_入れたものなら_local_share() -> None:
    assert resolve_data_dir(None, {}, None, HOME) == HOME / ".local/share/tansaku/data"


def test_チルダを開く() -> None:
    assert resolve_data_dir("~/x", {}, None, HOME) == Path("~/x").expanduser()


def test_リポジトリの_data_は_gitignore_に入っている() -> None:
    root = Path(__file__).parents[2]
    assert "/data/" in (root / ".gitignore").read_text().splitlines()


def test_前の置き場から地図とワークスペースを移す(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "workspaces" / "s1").mkdir(parents=True)
    (old / "workspaces" / "s1" / "a.py").write_text("x")
    (old / "maps.duckdb").write_bytes(b"db")
    moved = migrate_legacy(old, new)
    assert sorted(moved) == ["maps.duckdb", "workspaces"]
    assert (new / "maps.duckdb").read_bytes() == b"db"
    assert (new / "workspaces" / "s1" / "a.py").read_text() == "x"
    assert not (old / "maps.duckdb").exists()


def test_新しい置き場にもうあれば移さない(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / "maps.duckdb").write_bytes(b"old")
    (new / "maps.duckdb").write_bytes(b"new")
    assert migrate_legacy(old, new) == []
    assert (new / "maps.duckdb").read_bytes() == b"new"
    assert (old / "maps.duckdb").exists()


def test_同じ場所や前の置き場が無ければ何もしない(tmp_path: Path) -> None:
    assert migrate_legacy(tmp_path / "none", tmp_path / "new") == []
    assert migrate_legacy(tmp_path, tmp_path) == []

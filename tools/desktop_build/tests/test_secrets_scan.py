"""作った .app に秘密の値が入っていないかの検査（Issue #247）。"""

from pathlib import Path

from desktop_build.secrets_scan import scan

FAKE_ANT = "sk-ant-oat01-" + "A" * 90
FAKE_GH = "ghp_" + "b" * 36


def test_きれいなら何も出ない(tmp_path: Path) -> None:
    (tmp_path / "Contents").mkdir()
    (tmp_path / "Contents" / "Info.plist").write_text("<plist/>")
    assert scan(tmp_path) == []


def test_文字のファイルの中の_setup_token_を見つける(tmp_path: Path) -> None:
    (tmp_path / "config.py").write_text(f'TOKEN = "{FAKE_ANT}"\n')
    found = scan(tmp_path)
    assert [(f.path, f.kind) for f in found] == [("config.py", "Anthropic のトークン")]


def test_バイナリの中の_GitHub_のトークンも見つける(tmp_path: Path) -> None:
    (tmp_path / "lib.so").write_bytes(b"\x00\x01" + FAKE_GH.encode() + b"\xff")
    assert [f.kind for f in scan(tmp_path)] == ["GitHub のトークン"]


def test_秘密鍵を見つける(tmp_path: Path) -> None:
    (tmp_path / "k.txt").write_text("-----BEGIN " + "OPENSSH PRIVATE KEY-----\nxx\n")
    assert [f.kind for f in scan(tmp_path)] == ["秘密鍵"]


def test_入ってはいけないファイルを見つける(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("A=1")
    (tmp_path / "engine.json").write_text("{}")
    (tmp_path / "maps.duckdb").write_bytes(b"")
    (tmp_path / "workspaces" / "x").mkdir(parents=True)
    kinds = sorted((f.path, f.kind) for f in scan(tmp_path))
    assert kinds == [
        (".env", "入ってはいけないファイル"),
        ("engine.json", "入ってはいけないファイル"),
        ("maps.duckdb", "入ってはいけないファイル"),
        ("workspaces", "入ってはいけないファイル"),
    ]


def test_見つけた値そのものは返さない(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text(FAKE_ANT)
    (f,) = scan(tmp_path)
    assert FAKE_ANT not in repr(f)


def test_キーの頭だけの文字は秘密と見なさない(tmp_path: Path) -> None:
    # claude の実行ファイルには、キーの形を見分けるための頭の文字が入っている
    (tmp_path / "claude").write_bytes(b'startsWith("sk-ant-oat01-") ghp_ github_pat_')
    assert scan(tmp_path) == []

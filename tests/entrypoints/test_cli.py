"""CLI：地図・入口・流れ・届かない関数を出す。"""

import json
from pathlib import Path

import pytest

from tansaku.entrypoints.cli.main import main, outline_lines

SAMPLE = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
M = "sample_app"


@pytest.fixture(autouse=True)
def _cache_in_tmp(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """テストでは利用者のホームに地図を残さない。"""
    monkeypatch.setenv("TANSAKU_CACHE_DIR", str(tmp_path_factory.mktemp("tansaku-cache")))


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = main(list(args))
    return code, capsys.readouterr().out


def test_map_は数を出す(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "map", SAMPLE, "--json")
    data = json.loads(out)
    assert code == 0
    assert data["entry_points"] == 4
    assert data["calls"]["unresolved"] == 2
    assert data["unreached_functions"] == 3


def test_entries_は入口を並べる(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "entries", SAMPLE)
    assert code == 0
    assert f"fastapi route POST /orders  {M}.main.create_order" in out


def test_flow_は流れを出す(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "flow", SAMPLE, f"{M}.main.create_order", "--json")
    rows = json.loads(out)
    assert code == 0
    assert rows[0]["depth"] == 1
    assert {"src": f"{M}.main.create_order", "dst": f"{M}.db.get_db"} in [
        {"src": r["src"], "dst": r["dst"]} for r in rows
    ]
    assert any(r["status"] == "unresolved" for r in rows)


def test_flow_で無い入口は_2(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "flow", SAMPLE, "nope")
    assert code == 2
    assert "nope" in out


def test_unreachable_は手がかり付きで出す(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "unreachable", SAMPLE)
    assert code == 0
    assert f"{M}.util.unused_helper" in out and "no_inbound" in out


def test_cache_dir_に地図を残して使い回す(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    cache = str(tmp_path / "cache")
    code1, out1 = run(capsys, "map", SAMPLE, "--json", "--cache-dir", cache)
    assert (tmp_path / "cache" / "maps.duckdb").exists()
    code2, out2 = run(capsys, "map", SAMPLE, "--json", "--cache-dir", cache)
    assert code1 == code2 == 0
    assert json.loads(out1) == json.loads(out2)


def test_no_cache_なら残さない(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TANSAKU_CACHE_DIR", str(tmp_path / "c"))
    code, _ = run(capsys, "map", SAMPLE, "--no-cache")
    assert code == 0
    assert not (tmp_path / "c").exists()


def test_コマンドの名前は_tansaku() -> None:
    import tomllib

    root = Path(__file__).parents[2]
    data = tomllib.loads((root / "pyproject.toml").read_text())
    assert data["project"]["name"] == "tansaku"
    assert data["project"]["scripts"] == {"tansaku": "tansaku.entrypoints.cli.main:main"}


def test_既定の置き場はリポジトリの_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from tansaku.entrypoints.composition import data_dir

    monkeypatch.delenv("TANSAKU_CACHE_DIR", raising=False)
    monkeypatch.delenv("TANSAKU_DATA_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert data_dir() == Path(__file__).parents[2] / "data"


def test_roadmap_は段ごとに読む順を出す(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "roadmap", SAMPLE, "--json")
    data = json.loads(out)
    assert code == 0
    assert [s["id"] for s in data["steps"]] == ["overview", "entries", "core", "shared", "check"]
    entries = data["steps"][1]["items"]
    assert entries[0]["order"] == 1
    assert {"node_id", "label", "file", "line", "metrics", "target"} <= set(entries[0])
    assert f"{M}.main.create_order" in [i["node_id"] for i in entries]


def test_roadmap_は文字でも読める(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "roadmap", SAMPLE)
    assert code == 0
    assert "1. 全体の形をつかむ" in out
    assert "なぜ：" in out


def test_serve_は_127_0_0_1_でサーバーを立てる(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    seen: dict[str, object] = {}

    def fake_run(app: object, host: str, port: int) -> None:
        seen.update(app=app, host=host, port=port)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    assert main(["serve", "--port", "9999"]) == 0
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 9999


def test_engine_は置き場と標準入力の見張りを渡して_Engine_を起こす(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tansaku.entrypoints.engine import run as engine_run

    seen: dict[str, object] = {}

    def fake(data_dir: Path, static_dir: Path | None, **kw: object) -> int:
        seen.update(data_dir=data_dir, static_dir=static_dir, **kw)
        return 0

    monkeypatch.setattr(engine_run, "run_engine", fake)
    monkeypatch.setattr(engine_run, "exit_now", lambda code: seen.update(exit=code))
    assert main(["engine", "--data-dir", str(tmp_path), "--watch-stdin"]) == 0
    # 残った作業のスレッドを待たずにプロセスを終える（Issue #240）
    assert seen["exit"] == 0
    assert seen["data_dir"] == tmp_path
    assert seen["watch_stdin"] is True
    assert seen["port"] == 0


def test_受けない_URL_は_2_で終わる(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["map", "file:///etc"])
    out = capsys.readouterr()
    assert code == 2
    assert "受けない" in out.err


def test_無いフォルダは_2_で終わる(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code = main(["map", str(tmp_path / "nope")])
    assert code == 2
    assert "フォルダが無い" in capsys.readouterr().err


def test_手元のフォルダに_ref_は付けられない(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["map", SAMPLE, "--ref", "main"]) == 2


def test_no_cache_でも動いて一時のワークスペースを消す(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", None)
    code, out = run(capsys, "map", SAMPLE, "--json", "--no-cache")
    assert code == 0 and json.loads(out)["entry_points"] == 4
    assert not list(tmp_path.glob("tansaku-ws-*"))


def test_data_dir_に地図とワークスペースを置く(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, _ = run(capsys, "map", SAMPLE, "--data-dir", str(tmp_path / "d"))
    assert code == 0
    assert (tmp_path / "d" / "maps.duckdb").exists()
    assert (tmp_path / "d" / "workspaces").is_dir()


def test_course_は章の一覧と章のステップを出す(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "course", SAMPLE, "--json")
    data = json.loads(out)
    assert code == 0
    assert data["explained"] == data["reachable"]
    ids = [c["id"] for c in data["chapters"]]
    assert ids[:3] == ["intro", "architecture", "data"] and ids[-2:] == ["shared", "gaps"]
    code, out = run(capsys, "course", SAMPLE, "--chapter", "f1", "--json")
    assert code == 0
    assert json.loads(out)["steps"][0]["depth"] == 0
    assert "exits" in json.loads(out)["steps"][0]


def test_course_の無い章は_2(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run(capsys, "course", SAMPLE, "--chapter", "nope")
    assert code == 2


def test_分かれ道と出口は行の順に字下げどおり() -> None:
    """Issue #200：try の中の return が except より先に、1 段深く出る。"""
    step = {
        "blocks": [
            {"kind": "try", "line": 302, "line_end": 305, "depth": 0, "label": "try"},
            {"kind": "except", "line": 304, "line_end": 305, "depth": 0, "label": "except E"},
        ],
        "exits": [
            {"kind": "return", "line": 303, "text": "return x", "depth": 1},
            {"kind": "raise", "line": 305, "text": "raise Y", "depth": 1},
        ],
    }
    assert outline_lines(step, "  ") == [
        "     302  try",
        "     303    ↩ return x",
        "     304  except E",
        "     305    ↩ raise Y",
    ]

"""CLI：地図・入口・流れ・届かない関数を出す。"""

import json
from pathlib import Path

import pytest

from code_reading_assistant.entrypoints.cli.main import main

SAMPLE = str(Path(__file__).parents[1] / "fixtures" / "sample_repo")
M = "sample_app"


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

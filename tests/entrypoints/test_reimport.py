"""再取り込みで地図と本文を一緒に切り替える（Issue #293）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import tansaku.entrypoints.server.app as server
from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import StoreBusy


def client(data: Path | None) -> TestClient:
    return TestClient(server.create_app(cache_dir=data, credentials=MemoryCredentialStore()))


def check(c: TestClient, base: str, name: str, line: int) -> None:
    inside = c.get(f"{base}/inside", params={"node": f"main.{name}"}).json()
    assert inside["node"]["line"] == line
    params: dict[str, str | int] = {"file": "main.py", "start": line, "end": line}
    assert c.get(f"{base}/source", params=params).json()["lines"] == [f"def {name}():"]


def test_保存失敗と再起動後も直前の組を読む(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    src = tmp_path / "src"
    src.mkdir()
    body = {"source": str(src)}
    path = src / "main.py"
    path.write_text("def old():\n    return 1\n")
    c = client(data)
    first = c.post("/api/maps", json=body).json()
    base = f"/api/maps/{first['id']}"
    check(c, base, "old", 1)
    c.put(f"{base}/progress/guide", json={"value": 7})
    path.write_text("# next\n\ndef new():\n    return 2\n")

    def busy(*args: object) -> None:
        raise StoreBusy("busy")

    with monkeypatch.context() as patch:
        patch.setattr(server, "index_and_remember", busy)
        assert c.post("/api/maps", json=body).status_code == 503
    for reader in (c, client(data)):
        assert reader.get(base).json() == first
        check(reader, base, "old", 1)

    assert c.post("/api/maps", json=body).json()["id"] == first["id"]
    for reader in (c, client(data)):
        check(reader, base, "new", 3)
        assert reader.get(f"{base}/progress").json()["items"] == {"guide": 7}


def test_並行する取り込みが解析中の本文を変えない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from typing import Any

    from tansaku.application.ports import Workspace
    from tansaku.entrypoints.composition import open_source as original

    src = tmp_path / "repo"
    src.mkdir()
    path = src / "main.py"
    body = {"source": str(src)}
    data = tmp_path / "data"
    c = client(data)
    path.write_text("def old():\n    pass\n")
    base = "/api/maps/" + c.post("/api/maps", json=body).json()["id"]

    prepared, resume = Event(), Event()

    def pause(*args: Any, **kwargs: Any) -> Workspace:
        ws = original(*args, **kwargs)
        if not prepared.is_set():
            prepared.set()
            assert resume.wait(15)
        return ws

    monkeypatch.setattr(server, "open_source", pause)
    path.write_text("\ndef slow():\n    pass\n")
    with ThreadPoolExecutor() as pool:
        slow = pool.submit(c.post, "/api/maps", json=body)
        try:
            assert prepared.wait(10)
            check(c, base, "old", 1)
            path.write_text("\n\ndef fast():\n    pass\n")
            assert c.post("/api/maps", json=body).status_code == 200
            check(c, base, "fast", 3)
            other = client(data)
            check(other, base, "fast", 3)
        finally:
            resume.set()
        assert slow.result().status_code == 200
    check(c, base, "slow", 2)
    check(client(data), base, "slow", 2)
    # 既に読み戻した別のサーバーは、保持している地図の本文を引き続き読める。
    check(other, base, "fast", 3)


def test_記録の書き込み失敗で公開しない(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tansaku.adapters.store.duckdb_store import DuckDbGraphStore

    src = tmp_path / "repo"
    src.mkdir()
    path = src / "main.py"
    body = {"source": str(src)}
    data = tmp_path / "data"
    c = client(data)
    path.write_text("def old():\n    pass\n")
    base = "/api/maps/" + c.post("/api/maps", json=body).json()["id"]
    path.write_text("\ndef new():\n    pass\n")

    def busy(*args: object) -> None:
        raise StoreBusy("busy")

    monkeypatch.setattr(DuckDbGraphStore, "remember", busy)
    assert c.post("/api/maps", json=body).status_code == 503
    check(c, base, "old", 1)
    check(client(data), base, "old", 1)
    assert len(list(data.glob("workspaces/*/gen-*/.saved"))) == 1


@pytest.mark.parametrize("persistent", [False, True])
def test_解析失敗後も利用中のコピーが残る(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, persistent: bool
) -> None:
    import gc

    from tansaku.adapters.parsing.treesitter_python import TreeSitterParser

    src = tmp_path / "repo"
    src.mkdir()
    path = src / "main.py"
    body = {"source": str(src)}
    data = tmp_path / "data" if persistent else None
    c = client(data)
    path.write_text("def old():\n    pass\n")
    first = c.post("/api/maps", json=body).json()
    base = "/api/maps/" + first["id"]
    path.write_text("\ndef new():\n    pass\n")

    def fail(*args: object) -> None:
        raise RuntimeError("parse failed")

    with monkeypatch.context() as patch:
        patch.setattr(TreeSitterParser, "parse", fail)
        with pytest.raises(RuntimeError, match="parse failed"):
            c.post("/api/maps", json=body)
    gc.collect()
    check(c, base, "old", 1)
    if persistent:
        check(client(data), base, "old", 1)
    assert c.post("/api/maps", json=body).status_code == 200
    check(c, base, "new", 2)

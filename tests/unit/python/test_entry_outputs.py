"""入口自身の宣言と raise だけを地図と入出力に残す。"""

from pathlib import Path

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.usecases.indexing import SCHEMA_VERSION
from tansaku.application.usecases.operations import io_view
from tansaku.domain.map import CodeMap, MapKey
from tansaku.entrypoints.composition import index


def test_入口の宣言と例外を保存しても呼び先や内側の例外は混ぜない(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import FastAPI
import errors
app = FastAPI()
class Missing(Exception):
    def __init__(self): pass
def helper():
    raise LookupError
@other(response_model=Wrong)
@app.get("/", response_model=list[Public])
async def read() -> list[User] | None:
    def nested():
        raise KeyError
    class Inner:
        raise TypeError
    helper()
    try:
        raise Missing() from ValueError()
    except Missing:
        raise
    raise errors.Bad
    raise RuntimeError("private")
""")
    (tmp_path / "errors.py").write_text("class Bad(Exception): pass")
    graph = index(tmp_path)
    assert {
        (e.dst, e.target, e.line) for e in graph.edges if e.src == "api.read" and e.kind == "raises"
    } == {("api.Missing", None, 17), ("errors.Bad", None, 20), (None, "builtins.RuntimeError", 21)}
    key = MapKey("repo", "c", SCHEMA_VERSION, ())
    old = MapKey("repo", "c", 2, ())
    store = DuckDbGraphStore()
    try:
        store.save(old, CodeMap(nodes=graph.nodes))
        store.save(key, graph)
        loaded = store.load(key)
        legacy = store.load(old)
    finally:
        store.close()
    assert loaded is not None and legacy is not None
    view = io_view(loaded, "api.read")
    assert view["outputs"] == [
        {"kind": "response_model", "raw": "list[Public]", "line": 9},
        {"kind": "returns", "raw": "list[User] | None", "line": 10},
        {"kind": "raises", "raw": "Missing", "line": 17},
        {"kind": "raises", "raw": "errors.Bad", "line": 20},
        {"kind": "raises", "raw": "RuntimeError", "line": 21},
    ]
    assert io_view(legacy, "api.read")["outputs"] == []
    before = CodeMap(
        graph.nodes,
        [e for e in graph.edges if e.kind not in {"returns", "response_model", "raises"}],
        graph.entry_points,
    )
    assert {**view, "outputs": []} == io_view(before, "api.read")


def test_動的な式や例外の変数からクラスを推測しない(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import FastAPI
app = FastAPI()
def factory(): return ValueError()
from external import make_error
@app.get("/", response_model=choose())
def read(exc) -> list[choose()]:
    raise exc
    raise factory()
    raise make_error()
    raise choose()()
    raise lookup[key]
    raise (ValueError | KeyError)
    raise getattr(exc, "error")
    raise len([])
    raise (A if flag else B)
    raise
""")
    assert io_view(index(tmp_path), "api.read")["outputs"] == []


def test_型とモデルはクラスに結び別のルートの宣言も残す(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import APIRouter, HTTPException as HTTPError
router = APIRouter()
class Model: pass
@router.get("/", response_model=Model)
@router.post("/", response_model=None)
def read() -> Model:
    raise HTTPError(status_code=404)
""")
    graph = index(tmp_path)
    assert [(e.kind, e.dst) for e in graph.edges if e.kind == "returns"] == [
        ("returns", "api.Model")
    ]
    assert any(e.kind == "response_model" and e.dst == "api.Model" for e in graph.edges)
    assert io_view(graph, "api.read")["outputs"] == [
        {"kind": "response_model", "raw": "Model", "line": 4},
        {"kind": "response_model", "raw": "None", "line": 5},
        {"kind": "returns", "raw": "Model", "line": 6},
        {"kind": "raises", "raw": "HTTPError", "line": 7},
    ]

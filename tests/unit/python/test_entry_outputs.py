"""入口自身の宣言と raise だけを地図と入出力に残す。"""

from pathlib import Path

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.usecases.indexing import SCHEMA_VERSION
from tansaku.application.usecases.operations import io_view
from tansaku.domain.map import ClassShape, CodeMap, MapKey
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
        {
            "kind": "response_model",
            "raw": "list[Public]",
            "line": 9,
            "methods": ["GET"],
            "path": "/",
        },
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
        {"kind": "response_model", "raw": "Model", "line": 4, "methods": ["GET"], "path": "/"},
        {"kind": "response_model", "raw": "None", "line": 5, "methods": ["POST"], "path": "/"},
        {"kind": "returns", "raw": "Model", "line": 6},
        {"kind": "raises", "raw": "HTTPError", "line": 7},
    ]


def test_デコレータごとのメソッドとパスを保存して復元する(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import FastAPI, APIRouter
app = FastAPI()
router = APIRouter(prefix="/users")
@router.get(
    "/{id}",
    response_model=Public,
)
@router.post(path="/new", response_model=None)
@router.api_route("/", methods=["put", "PATCH"], response_model=Public)
def read() -> User:
    raise ValueError
app.include_router(router, prefix="/v1")
""")
    graph = index(tmp_path)
    expected = [
        {
            "kind": "response_model",
            "line": 6,
            "raw": "Public",
            "methods": ["GET"],
            "path": "/v1/users/{id}",
        },
        {
            "kind": "response_model",
            "line": 8,
            "raw": "None",
            "methods": ["POST"],
            "path": "/v1/users/new",
        },
        {
            "kind": "response_model",
            "line": 9,
            "raw": "Public",
            "methods": ["PUT", "PATCH"],
            "path": "/v1/users/",
        },
        {"kind": "returns", "line": 10, "raw": "User"},
        {"kind": "raises", "line": 11, "raw": "ValueError"},
    ]
    assert io_view(graph, "api.read")["outputs"] == expected
    key = MapKey("repo", "c", SCHEMA_VERSION, ())
    store = DuckDbGraphStore()
    try:
        store.save(key, graph)
        loaded = store.load(key)
        assert loaded is not None
        assert io_view(loaded, "api.read")["outputs"] == expected
    finally:
        store.close()


def test_動的な指定や複数の登録からルートを推測しない(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import FastAPI, APIRouter
app = FastAPI()
router = APIRouter(prefix=PREFIX)
other = APIRouter()
shared = APIRouter()
app.include_router(other, prefix=base)
app.include_router(shared, prefix="/a")
app.include_router(shared, prefix="/b")
@app.get(f"/{path}", response_model=A)
@app.api_route("/a", methods=["GET", method], response_model=B)
@app.api_route("/b", methods=verbs, response_model=C)
@app.api_route("/c", response_model=D)
@router.post("/x", response_model=E)
@other.get("/y", response_model=F)
@shared.get("/z", response_model=G)
@app.api_route("/d", methods={"GET"} | verbs, response_model=H)
def read(): pass
""")
    assert io_view(index(tmp_path), "api.read")["outputs"] == [
        {"kind": "response_model", "raw": raw, "line": line}
        for line, raw in enumerate("ABCDEFGH", 9)
    ]


def test_版4の列しかない地図は入口から対応を補わない(tmp_path: Path) -> None:
    import duckdb

    from tansaku.adapters.store.duckdb_store import map_id

    path = tmp_path / "old.db"
    key = MapKey("repo", "c", 4, ())
    mid = map_id(key)
    with duckdb.connect(str(path)) as con:
        con.execute("""CREATE TABLE nodes (
            map_id VARCHAR, id VARCHAR, kind VARCHAR, name VARCHAR, path VARCHAR,
            line_start INTEGER, line_end INTEGER, parent VARCHAR)""")
        con.execute(
            "INSERT INTO nodes VALUES (?, 'api.read', 'function', 'read', 'api.py', 4, 5, NULL)",
            [mid],
        )
        con.execute("""CREATE TABLE edges (
            map_id VARCHAR, src VARCHAR, dst VARCHAR, kind VARCHAR, status VARCHAR, reason VARCHAR,
            raw VARCHAR, line INTEGER, origin VARCHAR, confidence VARCHAR, target VARCHAR)""")
        con.execute(
            """INSERT INTO edges VALUES
            (?, 'api.read', NULL, 'response_model', 'unresolved', 'annotation',
             'None', 3, 'program', NULL, NULL)""",
            [mid],
        )
        con.execute("""CREATE TABLE entry_points (
            map_id VARCHAR, node_id VARCHAR, framework VARCHAR, kind VARCHAR, method VARCHAR,
            path VARCHAR)""")
        con.execute(
            "INSERT INTO entry_points VALUES (?, 'api.read', 'fastapi', 'route', 'GET', '/')", [mid]
        )
    store = DuckDbGraphStore(path)
    try:
        store.con.execute("INSERT INTO maps VALUES (?, 'repo', 'c', 4, [])", [mid])
        loaded = store.load(key)
        assert loaded is not None
        assert loaded.nodes[0].class_shape is ClassShape.UNKNOWN
        assert loaded.entry_points[0].route_name is None
        assert io_view(loaded, "api.read")["outputs"] == [
            {"kind": "response_model", "raw": "None", "line": 3}
        ]
    finally:
        store.close()


def test_入れ子の登録と展開した引数を区別する(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import FastAPI, APIRouter
outer = APIRouter(prefix="/outer")
inner = APIRouter(prefix="/inner")
dynamic = APIRouter(**options)
extra = APIRouter()
@inner.api_route("/x", methods=("GET", "post"), response_model=A)
@dynamic.get("/y", response_model=B)
@extra.get("/z", response_model=C)
def read(): pass
outer.include_router(router=inner, prefix="/v2")
outer.include_router(router=extra, **options)
def create():
    app = FastAPI()
    app.include_router(outer, prefix="/api")
    return app
""")
    assert io_view(index(tmp_path), "api.read")["outputs"] == [
        {
            "kind": "response_model",
            "raw": "A",
            "line": 6,
            "methods": ["GET", "POST"],
            "path": "/api/outer/v2/inner/x",
        },
        {"kind": "response_model", "raw": "B", "line": 7},
        {"kind": "response_model", "raw": "C", "line": 8},
    ]

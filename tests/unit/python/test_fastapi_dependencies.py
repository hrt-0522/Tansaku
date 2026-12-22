from pathlib import Path

from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.usecases.indexing import SCHEMA_VERSION
from tansaku.application.usecases.route_access import evidence
from tansaku.domain.map import MapKey
from tansaku.entrypoints.composition import index


def test_登録経路を越えて依存を混ぜない(tmp_path: Path) -> None:
    (tmp_path / "guards.py").write_text("""from fastapi import Depends as D
def gate(): pass
common = [D(gate)]
""")
    (tmp_path / "api.py").write_text("""from fastapi import APIRouter, Depends
def local(): pass
def item(): pass
def param(): pass
router = APIRouter(prefix="/items", dependencies=(Depends(local),))
@router.get("/", dependencies=[Depends(item)])
def show(x=Depends(param)): pass
""")
    (tmp_path / "main.py").write_text("""from fastapi import FastAPI, APIRouter, Security
from guards import common as policy
import api
def global_check(): pass
def nested(): pass
app = FastAPI(dependencies=[Security(global_check)])
outer = APIRouter()
outer.include_router(api.router, dependencies=[Security(nested)])
app.include_router(outer, prefix="/a", dependencies=policy)
app.include_router(api.router, prefix="/b")
""")
    graph = index(tmp_path)
    store = DuckDbGraphStore()
    try:
        key = MapKey("repo", "commit", SCHEMA_VERSION, ())
        store.save(key, graph)
        assert store.load(key) == graph
    finally:
        store.close()
    text = evidence(graph, "api.show", None)
    assert text and text.count("guards.gate") == 1 and text.count("main.global_check") == 2
    assert {e.path for e in graph.entry_points if e.node_id == "api.show"} == {
        "/a/items/",
        "/b/items/",
    }
    deps = [e for e in graph.edges if e.src == "api.show" and e.kind == "depends"]
    for path in ("/a/items/", "/b/items/"):
        expected = {"main.global_check", "api.local", "api.item", "api.param"}
        if path.startswith("/a"):
            expected.update({"guards.gate", "main.nested"})
        found = [e.dst for e in deps if e.route_path in (path, None)]
        assert set(found) == expected and len(found) == len(expected)


def test_型付きの依存と同じパスへの異なる登録は区別する(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import APIRouter, FastAPI, Depends
def secure(): pass
checks: list = [Depends(secure)]
router = APIRouter()
@router.get("/")
def root(): pass
a = FastAPI()
b = FastAPI()
a.include_router(router, dependencies=checks)
b.include_router(router)
""")
    graph = index(tmp_path)
    assert any(
        e.src == "api.root" and e.dst == "api.secure" and e.kind == "depends" for e in graph.edges
    )
    text = evidence(graph, "api.root", None)
    assert text and "登録先" in text and "未確認" in text
    assert text.count("api.secure") == 1


def test_型付きルーターでも引数の注入を登録ごとに重ねない(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text("""from fastapi import APIRouter, Depends
def gate(): pass
class Payload: pass
api: APIRouter = APIRouter(prefix="/v1", dependencies=[Depends(gate)])
@api.put("/")
@api.post("/")
def update(body: Payload): pass
""")
    graph = index(tmp_path)
    deps = [e for e in graph.edges if e.src == "api.update" and e.kind == "depends"]
    assert sum(e.reason == "body" for e in deps) == 1
    assert {(e.route_methods, e.route_path) for e in deps if e.dst == "api.gate"} == {
        (("PUT",), "/v1/"),
        (("POST",), "/v1/"),
    }

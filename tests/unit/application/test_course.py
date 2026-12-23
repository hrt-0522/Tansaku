"""ロードマップの教科書（章立て）：地図からプログラムが章とステップを決める（Issue #139・ADR 0049）。"""

from pathlib import Path

import pytest

from tansaku.application.usecases import roadmap, script_selection
from tansaku.application.usecases.course import course
from tansaku.domain.map import (
    CodeMap,
    Edge,
    EdgeKind,
    EdgeStatus,
    EntryPoint,
    Node,
    NodeKind,
)


def mod(i: str) -> Node:
    return Node(id=i, kind=NodeKind.MODULE, name=i.split(".")[-1], path=i.replace(".", "/") + ".py")


def fn(i: str, line: int = 1) -> Node:
    parent = i.rsplit(".", 1)[0]
    path = parent.replace(".", "/") + ".py"
    return Node(
        id=i,
        kind=NodeKind.FUNCTION,
        name=i.split(".")[-1],
        path=path,
        line_start=line,
        line_end=line + 5,
        parent=parent,
    )


def call(a: str, b: str, line: int = 0) -> Edge:
    return Edge(a, b, EdgeKind.CALLS, EdgeStatus.RESOLVED, line=line)


def sample(
    extra_edges: list[Edge] | None = None, extra_entries: list[EntryPoint] | None = None
) -> CodeMap:
    """api に入口が 3 つ。services は中核、util.log は共通の部品（3 つから呼ばれる末端）。"""
    mods = ["app", "app.api", "app.services", "app.util", "app.db", "app.models", "tests.test_api"]
    fns = [
        "app.api.create",
        "app.api.read",
        "app.api.health",
        "app.services.place",
        "app.services.validate",
        "app.services.find",
        "app.util.log",
        "app.db.save",
        "app.db.load",
        "app.util.unused",
        "tests.test_api.test_create",
    ]
    item = Node("app.models.Item", NodeKind.CLASS, "Item", "app/models.py", 3, 9, "app.models")
    return CodeMap(
        nodes=[mod(m) for m in mods] + [fn(f) for f in fns] + [item],
        edges=[
            call("app.api.create", "app.services.place", 2),
            call("app.services.place", "app.services.validate", 3),
            call("app.services.place", "app.db.save", 5),
            call("app.services.place", "app.util.log", 4),
            call("app.api.read", "app.services.find", 2),
            call("app.services.find", "app.db.load", 2),
            call("app.services.find", "app.util.log", 3),
            call("app.api.health", "app.util.log", 2),
            call("app.services.place", "app.models.Item", 2),
            call("app.services.find", "app.models.Item", 4),
            call("tests.test_api.test_create", "app.api.create", 1),
            Edge("app.api.health", None, EdgeKind.CALLS, EdgeStatus.EXTERNAL, raw="print", line=3),
            Edge(
                "app.db.load",
                None,
                EdgeKind.CALLS,
                EdgeStatus.UNRESOLVED,
                reason="attribute",
                raw="self.conn.get",
                line=4,
            ),
            *(extra_edges or []),
        ],
        entry_points=[
            EntryPoint("app.api.create", "fastapi", "route", "POST", "/items"),
            EntryPoint("app.api.read", "fastapi", "route", "GET", "/items/{id}"),
            EntryPoint("app.api.health", "fastapi", "route", "GET", "/health"),
            EntryPoint("tests.test_api.test_create", "pytest", "test"),
            *(extra_entries or []),
        ],
    )


def walk(c, chapter_id: str) -> list[tuple[str, int, str]]:  # type: ignore[no-untyped-def]
    return [(s.node_id, s.depth, s.status) for s in c.chapter(chapter_id).steps]


def test_章は_これは何か_全体の作り_データ_機能ごと_付録の順() -> None:
    c = course(sample())
    assert [ch.id for ch in c.chapters] == [
        "intro",
        "architecture",
        "data",
        "f1",
        "f2",
        "f3",
        "shared",
        "gaps",
    ]
    assert [ch.order for ch in c.chapters] == list(range(len(c.chapters)))


def test_機能の章は小さい流れから() -> None:
    c = course(sample())
    assert [c.chapter(i).entry for i in ("f1", "f2", "f3")] == [
        "app.api.health",
        "app.api.read",
        "app.api.create",
    ]
    assert c.chapter("f1").title == "GET /health"
    assert c.chapter("f1").part == "fastapi:app.api"


def test_ステップは呼ばれる順に深さつきで並び_共通の部品は付録を指す() -> None:
    c = course(sample())
    assert walk(c, "f3") == [
        ("app.api.create", 0, "explain"),
        ("app.services.place", 1, "explain"),
        ("app.models.Item", 2, "explained"),
        ("app.services.validate", 2, "explain"),
        ("app.util.log", 2, "shared"),
        ("app.db.save", 2, "explain"),
    ]
    log = next(s for s in c.chapter("f3").steps if s.node_id == "app.util.log")
    assert log.ref == "shared"
    place = c.chapter("f3").steps[1]
    assert (place.via, place.call_line, place.file, place.line) == (
        "app.api.create",
        2,
        "app/services.py",
        1,
    )


def test_前の章で説明した関数は_説明済みにして中を開かない() -> None:
    c = course(sample([call("app.api.read", "app.services.place", 9)]))
    # read が place も呼ぶので、create（届く 5）が read（届く 7）より先。read では place を開かない
    assert c.chapter("f2").entry == "app.api.create"
    steps = walk(c, "f3")
    assert ("app.services.place", 1, "explained") in steps
    assert not any(n == "app.services.validate" for n, _, _ in steps)
    place = next(s for s in c.chapter("f3").steps if s.node_id == "app.services.place")
    assert place.ref == "f2"


def test_届く関数は_どれかの章で必ず説明される() -> None:
    c = course(sample([call("app.api.read", "app.services.place", 9)]))
    assert c.reachable == 9
    assert c.explained == c.reachable
    assert c.unexplained == []


def test_中から別の関数へ届く部品は_共通の部品にせず開く() -> None:
    # log が関数を値として渡す（references）と、log の先にも届く関数がある
    m = sample(
        [Edge("app.util.log", "app.util.unused", EdgeKind.REFERENCES, EdgeStatus.RESOLVED, line=7)]
    )
    c = course(m)
    assert c.unexplained == []
    assert ("app.util.log", 1, "explain") in walk(c, "f1")
    assert [i.node_id for i in c.chapter("shared").items] == []


def test_新しく説明する関数の無い入口は_同じ形の入口として並べる() -> None:
    c = course(sample(extra_entries=[EntryPoint("app.services.place", "typer", "command")]))
    part = next(p for p in c.parts if p.id == "typer:app.services")
    assert part.chapters == []
    assert part.same_shape == ["app.services.place"]
    every = {ch.entry for ch in c.chapters if ch.entry} | {e for p in c.parts for e in p.same_shape}
    assert every == {"app.api.create", "app.api.read", "app.api.health", "app.services.place"}


def test_機能の章は入口の層の順_受け口_起動_そのほか_移行() -> None:
    """外から呼ばれる受け口を先に読む。同じ段の中は届く関数の少ない順（Issue #223）。"""
    m = sample()
    m.nodes += [
        mod("app.seed"),
        fn("app.seed.main"),
        fn("app.services.export"),
        mod("app.migrations"),
        mod("app.migrations.v1"),
        fn("app.migrations.v1.upgrade"),
    ]
    m.edges.append(call("app.seed.main", "app.db.save", 2))
    m.entry_points += [
        # 小さい入口ほど前に来ていたので、受け口より前に出てしまっていた
        EntryPoint("app.services.export", "library", "public_api"),
        EntryPoint("app.seed.main", "script", "script"),
        EntryPoint("app.migrations.v1.upgrade", "alembic", "migration"),
    ]
    c = course(m)
    entries = [ch.entry for ch in c.chapters if ch.kind == "feature"]
    routes = {"app.api.create", "app.api.read", "app.api.health"}
    assert set(entries[:3]) == routes
    assert entries[3:] == [
        "app.seed.main",
        "app.services.export",
        "app.migrations.v1.upgrade",
    ]
    assert c.unexplained == []


def test_DB_の移行は製品の機能より後ろ() -> None:
    m = sample()
    m.nodes += [mod("app.migrations"), mod("app.migrations.v1"), fn("app.migrations.v1.upgrade")]
    m.entry_points.append(EntryPoint("app.migrations.v1.upgrade", "alembic", "migration"))
    c = course(m)
    last = [ch for ch in c.chapters if ch.kind == "feature"][-1]
    assert last.entry == "app.migrations.v1.upgrade"
    assert last.title == "migration v1"


def test_DB_の移行は_版ごとに_upgrade_と_downgrade_を1章にまとめる() -> None:
    m = sample()
    m.nodes += [mod("app.migrations"), mod("app.migrations.v1"), mod("app.migrations.v2")]
    for v in ("v1", "v2"):
        for f in ("upgrade", "downgrade"):
            m.nodes.append(fn(f"app.migrations.{v}.{f}"))
            m.entry_points.append(EntryPoint(f"app.migrations.{v}.{f}", "alembic", "migration"))
    m.nodes.append(fn("app.migrations.v1.helper"))
    m.nodes.append(fn("app.migrations.env.run", line=1))
    m.entry_points.append(EntryPoint("app.migrations.env.run", "alembic", "env"))
    m.edges.append(call("app.migrations.v1.downgrade", "app.migrations.v1.helper", 5))
    c = course(m)
    mig = [ch for ch in c.chapters if ch.kind == "feature" and ch.title.startswith("migration")]
    assert [ch.title for ch in mig] == ["migration v1", "migration v2"]
    # 移行を流す仕組み（env）を、版の章より先に読む
    env = next(ch for ch in c.chapters if ch.entry == "app.migrations.env.run")
    assert env.order < mig[0].order
    v1 = mig[0]
    assert v1.entries == ["app.migrations.v1.upgrade", "app.migrations.v1.downgrade"]
    assert [(s.order, s.node_id, s.depth) for s in v1.steps] == [
        (1, "app.migrations.v1.upgrade", 0),
        (2, "app.migrations.v1.downgrade", 0),
        (3, "app.migrations.v1.helper", 1),
    ]
    assert c.explained == c.reachable
    assert all(
        ch.entries == [ch.entry] for ch in c.chapters if ch.kind == "feature" and ch not in mig
    )


def test_ぐるりと戻る呼び出しは_戻るとして止める() -> None:
    m = CodeMap(
        nodes=[mod("a"), fn("a.f"), fn("a.g")],
        edges=[call("a.f", "a.g", 2), call("a.g", "a.f", 3)],
        entry_points=[EntryPoint("a.f", "typer", "command")],
    )
    c = course(m)
    assert walk(c, "f1") == [("a.f", 0, "explain"), ("a.g", 1, "explain"), ("a.f", 2, "repeat")]


def test_ステップには外と結べない呼び出しを添える() -> None:
    c = course(sample())
    health = c.chapter("f1").steps[0]
    assert [(o.raw, o.status, o.line) for o in health.outside] == [("print", "external", 3)]
    load = next(s for s in c.chapter("f2").steps if s.node_id == "app.db.load")
    assert [(o.raw, o.status, o.reason) for o in load.outside] == [
        ("self.conn.get", "unresolved", "attribute")
    ]


def test_付録_共通の部品と_地図で追えないところ() -> None:
    c = course(sample())
    assert [i.node_id for i in c.chapter("shared").items] == ["app.util.log"]
    gaps = c.chapter("gaps")
    assert [(i.node_id, i.metrics["chapter"]) for i in gaps.items] == [("app.db.load", 4)]
    assert gaps.metrics["unreachable"] == 1  # app.util.unused


def test_大事なデータは_多くの章で使われるクラスの順() -> None:
    c = course(sample())
    assert [(i.node_id, i.metrics["chapters"]) for i in c.chapter("data").items] == [
        ("app.models.Item", 2)
    ]


def test_第0章は機能の一覧_第1章は層() -> None:
    c = course(sample())
    assert [i.node_id for i in c.chapter("intro").items] == ["fastapi:app.api"]
    assert c.chapter("intro").items[0].metrics == {"entries": 3, "chapters": 3}
    layer_ids = [i.node_id for i in c.chapter("architecture").items]
    assert "api" in layer_ids


def test_同じ地図ならいつも同じ() -> None:
    assert course(sample()) == course(sample())


def test_同じ地図なら_作った教科書を使い回す() -> None:
    """章を開くたびに何度も組み立てないように（Issue #218）。"""
    m = sample()
    first = course(m)
    assert course(m) is first
    # 地図の中身を入れ替えたら作り直す
    m.nodes[:] = [Node(n.id, n.kind, n.name, n.path, 1, 9, n.parent) for n in m.nodes]
    assert course(m) is not first


def test_ステップに分かれ道と出口の行と_呼び出しの入る分かれ道を添える() -> None:
    from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
    from tansaku.application.usecases.course import chapter_outline

    src = {
        "app/api.py": "def health():\n    if log():\n        print(1)\n    return 'ok'\n",
        "app/util.py": "def log():\n    pass\n",
    }
    m = sample()
    m.nodes[:] = [
        Node(n.id, n.kind, n.name, n.path, 1, 4, n.parent) if n.id == "app.api.health" else n
        for n in m.nodes
    ]
    c = course(m)
    out = chapter_outline(c.chapter("f1"), lambda rel: src[rel], TreeSitterScopeReader())
    head, log = out
    assert head["blocks"] == [
        {"kind": "if", "line": 2, "line_end": 3, "depth": 0, "label": "if log()"}
    ]
    assert head["exits"] == [{"kind": "return", "line": 4, "text": "return 'ok'", "depth": 0}]
    # log は health の 2 行目（if の条件）で呼ばれる。呼び出しの行を含む一番内側の分かれ道を付ける
    assert log["branch"] == {"kind": "if", "line": 2, "label": "if log()"}
    assert "blocks" not in log  # 共通の部品のステップは中を出さない


def test_各ステップは呼ばれ方_呼び出しか依存か_を持つ() -> None:
    from tansaku.entrypoints.composition import index

    c = course(index(Path(__file__).parents[2] / "fixtures" / "sample_repo"))
    ch = next(x for x in c.chapters if x.title == "POST /orders")
    edge = {s.node_id: s.edge for s in ch.steps}
    assert edge["sample_app.main.create_order"] is None  # 入口
    assert edge["sample_app.db.get_db"] == "depends"
    assert edge["sample_app.services.orders.OrderService.place"] == "calls"


def test_テスト入口だけならそこから章を作る() -> None:
    m = sample()
    m.entry_points = [ep for ep in m.entry_points if ep.framework == "pytest"]
    c = course(m)
    assert [ch.entry for ch in c.chapters if ch.kind == "feature"] == ["tests.test_api.test_create"]
    assert c.unexplained == []


def test_共有順位を決めるときも各入口からの探索は一度だけ(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = [f"app.f{i}" for i in range(12)]
    m = CodeMap(
        nodes=[mod("app"), *(fn(n) for n in entries), fn("app.a"), fn("app.z")],
        edges=[call(n, "app.z") for n in entries] + [call(n, "app.a") for n in entries[:5]],
        entry_points=[EntryPoint(n, "fastapi", "route", "GET", f"/{n}") for n in entries],
    )
    visits = []
    reach = roadmap._Graph.reach_functions

    def counted(graph: roadmap._Graph, start: str) -> set[str]:
        visits.append(start)
        return reach(graph, start)

    monkeypatch.setattr(roadmap._Graph, "reach_functions", counted)
    c = course(m)
    assert [i.node_id for i in c.chapter("shared").items] == ["app.z", "app.a"]
    assert sorted(visits) == sorted(entries)


def test_大事なデータは継承と属性と利用章数で選び例外で補う(tmp_path: Path) -> None:
    from tansaku.entrypoints.composition import index

    root = tmp_path / "src"
    root.mkdir()
    (root / "app.py").write_text("""
class Signal(RuntimeError):
    code: int
class A(Signal): pass
class B(Signal): pass
class C(Signal): pass
class D(Signal): pass
class E(Signal): pass
class F(Signal): pass
class Adapter: pass
class Record:
    value: int
class RecordError(Record): pass
class Worker:
    def __init__(self, db):
        self.db = db
class State:
    def __init__(self):
        self.page = 1
        self.done = False
def first():
    A(); B(); C(); D(); E(); F(); Adapter(); RecordError(); State(); Worker(None)
def second():
    F(); State()
def failures():
    B(); A()
""")
    cache = tmp_path / "cache"
    original = index(root, cache)
    m = index(root, cache)
    assert set(original.nodes) == set(m.nodes)

    def selected(*entries: str) -> list[str]:
        m.entry_points = [
            EntryPoint("app." + e, "fastapi", "route", "GET", "/" + e) for e in entries
        ]
        return [item.label for item in course(m).chapter("data").items]

    expected = ["RecordError", "State", "Adapter", "F", "A", "B", "C"]
    assert selected("first", "second") == expected
    assert course(m).chapter("data").metrics["omitted"] == 2
    m.nodes.reverse()
    m.edges.reverse()
    assert selected("first", "second") == expected
    assert selected("failures") == ["A", "B"]


def test_補助スクリプトだけでも全件と空の範囲を選べる() -> None:
    m = CodeMap([mod("scripts.x")], [], [EntryPoint("scripts.x", "script", "main")])
    assert script_selection.candidates(m) == {"scripts.x": "scripts/x.py"}
    assert not script_selection.select(m, {"scripts.x"}).entry_points
    assert m.entry_points
    m.entry_points.append(EntryPoint("scripts.x", "project_scripts", "script"))
    assert not script_selection.candidates(m)


def test_製品CLIと共通の関数は残し補助専用の依存先は外す() -> None:
    from tansaku.domain.map import check_map

    m = CodeMap(
        [mod("scripts.cli"), mod("scripts.helper"), mod("lib"), mod("private"), fn("lib.shared")],
        [
            call("scripts.helper", "private"),
            call("scripts.helper", "lib.shared"),
            call("scripts.cli", "lib.shared"),
        ],
        [
            EntryPoint("scripts.cli", "project_scripts", "script"),
            EntryPoint("scripts.helper", "script", "main"),
        ],
    )
    assert script_selection.candidates(m) == {"scripts.helper": "scripts/helper.py"}
    result = script_selection.select(m, {"scripts.helper"})
    assert not check_map(result)
    assert [n.id for n in result.nodes] == ["scripts.cli", "lib", "lib.shared"]
    assert len(m.nodes) == 5 and len(m.edges) == 3


def test_補助入口のステップ数と選択後の章を実際に組み立てて数える() -> None:
    m = CodeMap()
    for name, size in [("scripts.build_docs_data", 1907), ("product", 2724)]:
        m.nodes.append(mod(name))
        m.entry_points.append(EntryPoint(name, "script", "main"))
        for i in range(1, size):
            target = f"{name}.work_{i}"
            m.nodes.append(fn(target))
            m.edges.append(call(name, target, i))
    items = script_selection.candidates(m)
    before = script_selection.Selection(items, set(), m).view(m)
    assert before["steps"] == 4631
    assert before["items"][0]["steps"] == 1907
    selected = script_selection.select(m, set(items))
    after = script_selection.Selection(items, set(items), selected).view(m)
    assert after["steps"] == 2724
    assert course(selected).chapter("f2").entry == course(m).chapter("f2").entry == "product"


def test_補助入口を外しても登録経路と認可の根拠を保つ(tmp_path: Path) -> None:
    from shutil import copytree

    from tansaku.application.usecases.route_access import evidence
    from tansaku.entrypoints.composition import index

    root = copytree(Path(__file__).parents[2] / "fixtures/shared_auth", tmp_path / "repo")
    (root / "scripts").mkdir()
    (root / "scripts/report.py").write_text(
        "from security import required_scope\nif __name__ == '__main__': required_scope(None)\n"
    )
    original = index(root)
    items = script_selection.candidates(original)
    assert len(items) == 1
    selected = script_selection.select(original, set(items))

    def read(path: str) -> str:
        return (root / path).read_text()

    for entry, scope in [
        ("catalog.browse", "read"),
        ("catalog.modify", "operate"),
        ("catalog.history", "admin"),
        ("session.begin", "公開例外"),
    ]:
        access = evidence(selected, entry, read)
        assert access and scope in access
        assert access == evidence(original, entry, read)
        assert evidence(selected, entry, None) == evidence(original, entry, None)


def test_補助入口は明示したものだけ含め新しい候補と他のリポジトリは除外する() -> None:
    from tansaku.adapters.store.memory import MemoryInsightStore

    store = MemoryInsightStore()
    load = script_selection.Selection.load

    def graph(*names: str) -> CodeMap:
        m = CodeMap()
        for name in names:
            m.nodes.extend([mod(name), fn(name + ".run")])
            m.edges.append(call(name, name + ".run", 1))
            m.entry_points.append(EntryPoint(name, "script", "main"))
        return m

    original = graph("scripts.a", "tools.b", "product")
    assert load(original, store, "r").excluded == {"scripts.a", "tools.b"}
    store.put("scripts", "r\0scripts", "v1", {"excluded": []})
    all_scripts = load(original, store, "r")
    assert not all_scripts.excluded
    all_scripts.save(store, "r")
    changed = graph("scripts.a", "tools.b", "scripts.new", "product")
    assert load(changed, store, "r").excluded == {"scripts.new"}
    assert load(changed, store, "other").excluded == {"scripts.a", "tools.b", "scripts.new"}
    store.put("scripts", "other\0scripts", "v1", {"excluded": ["tools.b"]})
    assert load(original, store, "other").excluded == {"tools.b"}

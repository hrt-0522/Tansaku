"""読み方のロードマップ：地図からプログラムが、何から・どの順で・どの粒度で読むかを選ぶ。"""

from tansaku.application.usecases.roadmap import Limits, is_aside_module, roadmap
from tansaku.domain.map import (
    CodeMap,
    Confidence,
    Edge,
    EdgeKind,
    EdgeStatus,
    EntryPoint,
    Node,
    NodeKind,
    Origin,
)


def mod(i: str) -> Node:
    return Node(id=i, kind=NodeKind.MODULE, name=i.split(".")[-1], path=i.replace(".", "/") + ".py")


def fn(i: str) -> Node:
    parent = i.rsplit(".", 1)[0]
    return Node(id=i, kind=NodeKind.FUNCTION, name=i.split(".")[-1], path="x.py", parent=parent)


def call(a: str, b: str) -> Edge:
    return Edge(a, b, EdgeKind.CALLS, EdgeStatus.RESOLVED)


def sample() -> CodeMap:
    """api に入口が 3 つ。services は中核、util.log は共通の部品。テストが 1 つ。"""
    mods = ["app", "app.api", "app.services", "app.util", "app.db", "tests.test_api"]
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
    return CodeMap(
        nodes=[mod(m) for m in mods] + [fn(f) for f in fns],
        edges=[
            call("app.api.create", "app.services.place"),
            call("app.services.place", "app.services.validate"),
            call("app.services.place", "app.db.save"),
            call("app.services.place", "app.util.log"),
            call("app.api.read", "app.services.find"),
            call("app.services.find", "app.db.load"),
            call("app.services.find", "app.util.log"),
            call("app.api.health", "app.util.log"),
            call("tests.test_api.test_create", "app.api.create"),
            Edge("app.api.health", None, EdgeKind.CALLS, EdgeStatus.EXTERNAL, raw="print"),
        ],
        entry_points=[
            EntryPoint("app.api.create", "fastapi", "route", "POST", "/items"),
            EntryPoint("app.api.read", "fastapi", "route", "GET", "/items/{id}"),
            EntryPoint("app.api.health", "fastapi", "route", "GET", "/health"),
            EntryPoint("tests.test_api.test_create", "pytest", "test"),
        ],
    )


def ids(r, key: str) -> list[str]:  # type: ignore[no-untyped-def]
    return [i.node_id for i in r.step(key).items]


def test_段は上から下への順に並ぶ() -> None:
    r = roadmap(sample())
    assert [s.id for s in r.steps] == ["overview", "entries", "core", "shared", "check"]
    assert all(s.why and s.how for s in r.steps)


def test_全体の形はテストを除いたまとまりを大きい順に出す() -> None:
    r = roadmap(sample())
    assert ids(r, "overview") == ["app.api", "app.services", "app.db", "app.util"]


def test_代表の入口は届く関数を多く覆う順に選び_小さい流れから読む() -> None:
    r = roadmap(sample(), Limits(entries=2))
    # create（5 関数）を先に選び、read（新しく read・find・load）を次に。
    # health は自分のほかに新しく覆うものが無いので選ばない
    assert ids(r, "entries") == ["app.api.read", "app.api.create"]
    assert r.step("entries").omitted == 1
    assert r.covered == 8
    assert r.reachable == 9


def test_新しく覆うものが無い入口は選ばない() -> None:
    r = roadmap(sample())
    assert "app.api.health" not in ids(r, "entries")
    assert r.step("entries").omitted == 1


def test_中核のモジュールは多くの入口から届くもの_共通の部品だけのものは除く() -> None:
    r = roadmap(sample())
    assert ids(r, "core") == ["app.api", "app.services", "app.db"]


def test_共通の部品は多くから呼ばれ_先に呼ぶものが無い関数() -> None:
    r = roadmap(sample())
    assert ids(r, "shared") == ["app.util.log"]


def test_確かめる段は代表の入口に届くテストを出す() -> None:
    r = roadmap(sample())
    items = r.step("check").items
    assert [(i.node_id, i.target) for i in items] == [
        ("tests.test_api.test_create", "app.api.create")
    ]


def test_テストが無ければ無いと出す() -> None:
    m = sample()
    m.entry_points = [e for e in m.entry_points if e.framework != "pytest"]
    r = roadmap(m)
    assert r.step("check").items == []
    assert "見つからない" in r.step("check").how


def test_上限で絞った数は_ほか_N_件で残す() -> None:
    r = roadmap(sample(), Limits(groups=2, shared=0))
    assert len(r.step("overview").items) == 2
    assert r.step("overview").omitted == 2
    assert r.step("shared").omitted == 1


def test_LLM_が足したつながりは使わない() -> None:
    m = sample()
    m.edges.append(
        Edge(
            "app.api.health",
            "app.util.unused",
            EdgeKind.CALLS,
            EdgeStatus.CANDIDATE,
            reason="llm",
            origin=Origin.LLM,
            confidence=Confidence.LOW,
        )
    )
    assert roadmap(m).reachable == 9


def test_入口がテストだけなら_テストを入口にする() -> None:
    m = sample()
    m.entry_points = [e for e in m.entry_points if e.framework == "pytest"]
    r = roadmap(m)
    assert ids(r, "entries") == ["tests.test_api.test_create"]


def test_同じ地図なら同じロードマップ() -> None:
    assert roadmap(sample()) == roadmap(sample())


def test_段と項目に読む順と場所が付く() -> None:
    r = roadmap(sample())
    assert [s.order for s in r.steps] == [1, 2, 3, 4, 5]
    entries = r.step("entries").items
    assert [i.order for i in entries] == list(range(1, len(entries) + 1))
    read = entries[0]
    assert read.file == "x.py"
    assert read.metrics == {"reach": 4, "new": 3}


def with_example() -> CodeMap:
    """docs_src に使い方の見本が 1 つ。見本は中核に数えず、確かめる段で使う。"""
    m = sample()
    m.nodes += [mod("docs_src"), mod("docs_src.tutorial"), fn("docs_src.tutorial.demo")]
    m.edges.append(call("docs_src.tutorial.demo", "app.api.read"))
    m.entry_points.append(EntryPoint("docs_src.tutorial.demo", "fastapi", "route", "GET", "/d"))
    return m


def test_見本のフォルダは全体の形と代表の入口に入れない() -> None:
    r = roadmap(with_example())
    assert "docs_src" not in ids(r, "overview")
    assert "docs_src.tutorial.demo" not in ids(r, "entries")
    assert "docs_src.tutorial" not in ids(r, "core")


def test_見本は確かめる段で使う() -> None:
    r = roadmap(with_example())
    assert ("docs_src.tutorial.demo", "app.api.read") in [
        (i.node_id, i.target) for i in r.step("check").items
    ]


def test_モノレポの名前でも_テスト・見本・スパイクは全体の形に入れない() -> None:
    m = sample()
    for i in [
        "spikes/graph_index/tests.test_x",
        "tests/fixtures/cli/cliapp.main",
        "spikes/graph_index/graph_index_spike.cli",
    ]:
        m.nodes.append(mod(i))
        m.nodes.append(fn(i + ".f"))
    r = roadmap(m)
    got = ids(r, "overview")
    assert not any(g.startswith(("spikes", "tests")) for g in got), got


def test_名前に出ないフォルダでも_ファイルの場所でテスト・見本とみなす() -> None:
    assert is_aside_module("pkg_c", "tests/fixtures/monorepo/c/pkg_c/__init__.py")
    assert is_aside_module("scripts.compare", "spikes/graph_index/scripts/compare.py")
    assert not is_aside_module("app.main", "src/app/main.py")

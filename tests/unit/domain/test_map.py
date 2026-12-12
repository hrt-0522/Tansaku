"""地図の形と、その決まり（docs/design/data.md）。"""

import pytest

from code_reading_assistant.domain.map import (
    CodeMap,
    Confidence,
    Edge,
    EdgeKind,
    EdgeStatus,
    EntryPoint,
    MapKey,
    Node,
    NodeKind,
    Origin,
    check_map,
)


def fn(id_: str, parent: str | None = "m") -> Node:
    return Node(id=id_, kind=NodeKind.FUNCTION, name=id_, path="m.py", parent=parent)


MOD = Node(id="m", kind=NodeKind.MODULE, name="m", path="m.py")


def calls(
    src: str,
    dst: str | None,
    status: EdgeStatus = EdgeStatus.RESOLVED,
    *,
    reason: str | None = None,
    raw: str | None = None,
    origin: Origin = Origin.PROGRAM,
    confidence: Confidence | None = None,
) -> Edge:
    return Edge(
        src=src,
        dst=dst,
        kind=EdgeKind.CALLS,
        status=status,
        reason=reason,
        raw=raw,
        origin=origin,
        confidence=confidence,
    )


def test_種類と状態は文字列として残せる() -> None:
    assert str(EdgeKind.CALLS) == "calls"
    assert str(EdgeStatus.UNRESOLVED) == "unresolved"
    assert EdgeKind("depends") is EdgeKind.DEPENDS


def test_つながりは既定でプログラムが足したもの() -> None:
    e = calls("a", "b")
    assert e.origin is Origin.PROGRAM
    assert e.confidence is None


def test_正しい地図は決まりを守る() -> None:
    m = CodeMap(
        nodes=[MOD, fn("a"), fn("b")],
        edges=[
            calls("a", "b"),
            calls("a", None, EdgeStatus.UNRESOLVED, reason="getattr", raw="getattr(x, n)()"),
            calls("a", None, EdgeStatus.EXTERNAL, raw="print"),
        ],
        entry_points=[EntryPoint(node_id="a", framework="script", kind="main")],
    )
    assert check_map(m) == []


def test_同じ_id_の点があると外れる() -> None:
    errors = check_map(CodeMap(nodes=[MOD, fn("a"), fn("a")]))
    assert any("a" in e and "重なり" in e for e in errors)


def test_無い点を指すつながりは外れる() -> None:
    errors = check_map(CodeMap(nodes=[MOD, fn("a")], edges=[calls("a", "zzz")]))
    assert any("zzz" in e for e in errors)


def test_無い点から出るつながりは外れる() -> None:
    errors = check_map(CodeMap(nodes=[MOD, fn("a")], edges=[calls("zzz", "a")]))
    assert any("zzz" in e for e in errors)


@pytest.mark.parametrize("status", [EdgeStatus.RESOLVED, EdgeStatus.CANDIDATE])
def test_結んだつながりと候補には結び先が要る(status: EdgeStatus) -> None:
    errors = check_map(CodeMap(nodes=[MOD, fn("a")], edges=[calls("a", None, status)]))
    assert any("結び先" in e for e in errors)


def test_結べないつながりは理由が要り_結び先を持たない() -> None:
    m = CodeMap(nodes=[MOD, fn("a"), fn("b")], edges=[calls("a", "b", EdgeStatus.UNRESOLVED)])
    errors = check_map(m)
    assert any("理由" in e for e in errors)
    assert any("結び先" in e for e in errors)


def test_LLM_が足したつながりは候補で確からしさが要る() -> None:
    nodes = [MOD, fn("a"), fn("b")]
    bad = calls("a", "b", EdgeStatus.RESOLVED, origin=Origin.LLM, confidence=Confidence.HIGH)
    errors = check_map(CodeMap(nodes=nodes, edges=[bad]))
    assert any("LLM" in e and "候補" in e for e in errors)
    no_conf = calls("a", "b", EdgeStatus.CANDIDATE, reason="llm", origin=Origin.LLM)
    assert any("確からしさ" in e for e in check_map(CodeMap(nodes=nodes, edges=[no_conf])))
    ok = calls(
        "a", "b", EdgeStatus.CANDIDATE, reason="llm", origin=Origin.LLM, confidence=Confidence.LOW
    )
    assert check_map(CodeMap(nodes=nodes, edges=[ok])) == []


def test_無い親を持つ点は外れる() -> None:
    errors = check_map(CodeMap(nodes=[fn("a", parent="nope")]))
    assert any("nope" in e for e in errors)


def test_無い点の入口は外れる() -> None:
    errors = check_map(
        CodeMap(nodes=[MOD], entry_points=[EntryPoint(node_id="x", framework="f", kind="k")])
    )
    assert any("x" in e and "入口" in e for e in errors)


def test_地図の鍵はアダプターの組の並びに寄らない() -> None:
    a = MapKey(repo="r", commit="c", schema_version=1, adapters=("fastapi", "pytest"))
    b = MapKey(repo="r", commit="c", schema_version=1, adapters=("pytest", "fastapi"))
    assert a == b
    assert a.adapters == ("fastapi", "pytest")

"""章の終わりの確認の問題：コードの事実から問題と正解を作る（Issue #224）。"""

from dataclasses import asdict
from typing import Any

from test_course import call, fn, mod, sample

from tansaku.application.usecases.checks import MAX_QUESTIONS, chapter_checks
from tansaku.application.usecases.course import course
from tansaku.domain.map import CodeMap, EntryPoint


def _map() -> CodeMap:
    m = sample()
    m.nodes += [mod("app.stats"), fn("app.stats.count")]
    m.edges.append(call("app.api.read", "app.stats.count", 9))
    m.nodes += [fn("app.api.ping"), fn("app.services.other")]
    m.edges.append(call("app.api.ping", "app.services.other", 2))
    m.entry_points.append(EntryPoint("app.api.ping", "fastapi", "route", "GET", "/ping"))
    return m


def _chapter(c, entry: str):  # type: ignore[no-untyped-def]
    return next(ch for ch in c.chapters if ch.entry == entry)


def _rows(ch) -> list[dict[str, Any]]:  # type: ignore[no-untyped-def]
    rows = []
    for s in ch.steps:
        row = asdict(s)
        if s.node_id == "app.services.place":
            row["blocks"] = [
                {"kind": "if", "line": 3, "line_end": 4, "depth": 0, "label": "if ok"},
                {"kind": "else", "line": 5, "line_end": 6, "depth": 0, "label": "else"},
                {"kind": "for", "line": 7, "line_end": 8, "depth": 0, "label": "for x in xs"},
            ]
            row["exits"] = [{"kind": "raise", "line": 6, "text": "raise Bad()", "depth": 1}]
        if s.node_id == "app.services.validate":
            row["branch"] = {"kind": "if", "line": 3, "label": "if ok"}
            row["exits"] = [{"kind": "return", "line": 2, "text": "return True", "depth": 0}]
        if s.node_id == "app.db.save":
            row["exits"] = [{"kind": "return", "line": 2, "text": "return item.id", "depth": 0}]
        rows.append(row)
    return rows


def _by_kind(qs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for q in qs:
        out.setdefault(q["kind"], q)  # 同じ種類は最初の問題
    return out


def _right(q: dict[str, Any]) -> list[str]:
    return [q["choices"][i] for i in q["answer"]]


def test_呼ばれる順番を問う() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.create")
    q = _by_kind(chapter_checks(ch, c))["order"]
    assert q["prompt"] == "`place` の中で、`validate` の次に呼ばれる関数はどれですか。"
    assert _right(q) == ["log"]
    assert 3 <= len(q["choices"]) <= 4
    assert not q["multi"]
    assert ch.steps[[s.node_id for s in ch.steps].index("app.util.log")].order == q["step"]


def test_変えると響く章を問う_正解はほかに使う章() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.create")
    q = _by_kind(chapter_checks(ch, c))["impact"]
    assert "`log`" in q["prompt"]
    assert q["multi"]
    titles = {x.title: x.order for x in c.chapters}
    read, health = (f"第 {titles[t]} 章 {t}" for t in ("GET /items/{id}", "GET /health"))
    ping = f"第 {titles['GET /ping']} 章 GET /ping"
    assert sorted(_right(q)) == sorted([read, health])
    assert ping in q["choices"]


def test_分かれ道と出口は_関数の中の行から問う() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.create")
    qs = _by_kind(chapter_checks(ch, c, _rows(ch)))
    branch = qs["branch"]
    assert branch["prompt"] == (
        "`place` の中で、`validate` が呼ばれるのは、どの文（if・for・try など）の中ですか。"
    )
    assert _right(branch) == ["if ok"]
    assert set(branch["choices"]) == {"if ok", "else", "for x in xs"}
    exit_ = qs["exit"]
    assert exit_["prompt"] == "`place` の中にある行はどれですか。"  # 例外を投げる関数を先に
    assert _right(exit_) == ["raise Bad()"]
    assert set(exit_["choices"]) == {"raise Bad()", "return True", "return item.id"}


def test_ソースが無ければ_分かれ道と出口の問題は出さない() -> None:
    c = course(_map())
    kinds = {q["kind"] for q in chapter_checks(_chapter(c, "app.api.create"), c)}
    assert "branch" not in kinds and "exit" not in kinds


def test_同じ行の呼び出しは順番を問わない() -> None:
    """候補が複数ある呼び出しや f(g()) は、どちらが先か言えない。"""
    m = _map()
    m.edges[:] = [
        call(e.src, e.dst, 3) if e.dst == "app.util.log" and e.src == "app.services.place" else e
        for e in m.edges
    ]
    c = course(m)
    ch = _chapter(c, "app.api.create")
    orders = [q for q in chapter_checks(ch, c) if q["kind"] == "order"]
    assert orders == []  # validate と log が同じ行なので、残るのは save だけ


def test_開くたびに同じ問題と並び() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.create")
    assert chapter_checks(ch, c, _rows(ch)) == chapter_checks(ch, c, _rows(ch))


def test_問題は_5_問まで_機能の章のほかは出さない() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.create")
    assert len(chapter_checks(ch, c, _rows(ch))) <= MAX_QUESTIONS
    assert chapter_checks(c.chapter("intro"), c) == []
    for x in c.chapters:
        for q in chapter_checks(x, c):
            assert q["answer"] and all(0 <= i < len(q["choices"]) for i in q["answer"])
            assert len(set(q["choices"])) == len(q["choices"])


def test_入口が直接使うものを問う_小さな章にも問題が出る() -> None:
    c = course(_map())
    ch = _chapter(c, "app.api.read")
    q = _by_kind(chapter_checks(ch, c))["uses"]
    assert q["prompt"] == (
        "`read` が直接呼んだり使ったりしているものはどれですか。当てはまるものを全部選んでください。"
    )
    assert sorted(_right(q)) == ["count", "find"]
    assert set(q["choices"]) - {"count", "find"} <= {"place", "validate", "save", "other"}

"""教科書の語り役（Narrator。Issue #145・#152）：本の前半を 1 回、機能の章ごとに 1 回頼む。偽物の LLM で確かめる。"""

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from shutil import copytree
from typing import Any
from unittest.mock import patch

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.adapters.store.memory import MemoryInsightStore
from tansaku.application.ports import LlmFailed, ToolSpec
from tansaku.application.usecases import narrator as uc
from tansaku.application.usecases import narrator_prompt as P
from tansaku.application.usecases.course import Chapter, Course, Step, course
from tansaku.application.usecases.pool import Pool
from tansaku.application.usecases.route_access import evidence
from tansaku.domain import narration as N
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EdgeStatus, EntryPoint, Node, NodeKind
from tansaku.domain.narration import Checked
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
REPO = "/repo"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text()


def chapter_answer(task: dict[str, Any], bad: bool) -> dict[str, Any]:
    return {
        "intro": "注文を受け付けると、保存した結果が返ります。",
        "access": "ログインしていなくても使えます。",
        "prerequisites": [
            {"term": "依存の注入", "explain": "必要な部品を外から渡してもらう書き方です。"}
        ],
        "steps": [
            {
                "step": n,
                "summary": f"{n} 番目の関数の要点です。",
                "what": "`ghost` を呼びます。" if bad else f"{n} 番目の関数が働きます。",
                "why": "入口を薄く保つためです。",
                "tip": "",
            }
            for n in task["asked"]
        ],
        "flow": "入力は検査され、保存され、結果が返ります。",
        "pitfalls": ["例外の扱いに気を付けます。"],
        "questions": [{"q": "空の注文はどうなりますか。", "a": "例外になります。"}],
    }


def book_answer(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "product": {
            "purpose": "品物と注文を扱う Web API です。",
            "problem": "注文の手作業を減らします。",
            "users": "店の画面から使います。",
        },
        "use_cases": [
            {
                "title": "注文する",
                "story": "品物を選んで注文します。",
                "entry": task["entries"][0]["id"],
            }
        ],
        "glossary": [{"term": "注文", "meaning": "品物と数をまとめたものです。"}],
        "stack": [{"name": "FastAPI", "role": "HTTP の入口を作ります。"}],
        "design": {
            "idea": "入口と処理を分けています。",
            "journey": "リクエストは入口から処理へ進み、保存されます。",
            "where_to_add": "新しい入口は routers に足します。",
            "cautions": [],
        },
        "data": [
            {
                "class": c["id"],
                "represents": "注文を表します。",
                "fields": "品物を持ちます。",
                "lifecycle": "入口で作られます。",
            }
            for c in task["classes"][:1]
        ],
    }


class FakeNarrator:
    def __init__(self, broken_once: bool = False) -> None:
        self.runs: list[dict[str, Any]] = []
        self.broken_once = broken_once

    async def run(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[ToolSpec],
        env: dict[str, str],
        schema: dict[str, Any],
        max_turns: int,
    ) -> dict[str, Any]:
        task = json.loads(prompt.split(uc.TASK_MARK, 1)[1])
        self.runs.append({"system": system, "task": task, "schema": schema, "prompt": prompt})
        if task["kind"] == "book_data":
            return {"data": book_answer({**task, "entries": [{"id": "unused"}]})["data"]}
        if task["kind"] == "book":
            return book_answer(task)
        if task["kind"] == "chapter_more":
            return {"steps": chapter_answer(task, False)["steps"]}
        bad = self.broken_once
        self.broken_once = False
        return chapter_answer(task, bad)


def _narrate(
    code_map: CodeMap, model: FakeNarrator, store: MemoryInsightStore, read: Any = _read
) -> dict[str, int]:
    return asyncio.run(
        uc.narrate(code_map, model, store, {}, repo=REPO, read=read, scopes=TreeSitterScopeReader())
    )


def chapter_runs(model: FakeNarrator) -> list[dict[str, Any]]:
    return [r for r in model.runs if r["task"]["kind"] == "chapter"]


def test_本の前半を1回_機能の章ごとに1回_この章で説明する関数だけを頼む(code_map: CodeMap) -> None:
    model = FakeNarrator()
    got = _narrate(code_map, model, MemoryInsightStore())
    feats = [ch for ch in course(code_map).chapters if ch.kind == "feature"]
    assert model.runs[0]["task"]["kind"] == "book"
    assert len(chapter_runs(model)) == len(feats) == got["chapters"]
    task = chapter_runs(model)[1]["task"]  # POST /orders
    # この章で初めて出る関数と、この章で初めて出る共通の部品（`log`）
    assert task["asked"] == [
        s.order
        for s in feats[1].steps
        if s.status == "explain" or s.node_id == "sample_app.util.log"
    ]
    step1 = task["steps"][0]
    assert step1["source"].startswith("17|")
    assert step1["exits"] == ["return svc.place(payload)"]
    assert "intro" in chapter_runs(model)[0]["schema"]["required"]
    book = model.runs[0]["task"]
    assert book["entries"] and book["features"]
    assert (
        "読む人" in model.runs[0]["system"] and "地図" in model.runs[0]["system"]
    )  # 作りの話を書かない決まり


def test_ソースを送らないときは本文を入れない(code_map: CodeMap) -> None:
    model = FakeNarrator()
    _narrate(code_map, model, MemoryInsightStore(), read=None)
    assert all("source" not in s for r in chapter_runs(model) for s in r["task"]["steps"])
    assert "readme" not in model.runs[0]["task"]


def test_文は章と各ステップに_AI_の印つきで付く(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _narrate(code_map, FakeNarrator(), store)
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    view = {
        "id": ch.id,
        "kind": "feature",
        "steps": [{"order": s.order, "status": s.status} for s in ch.steps],
    }
    out = uc.attach(
        view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader(), code_map=code_map
    )
    assert out["ai"]["intro"] == "注文を受け付けると、保存した結果が返ります。"
    assert "未確認" in out["ai"]["access"]
    assert out["ai"]["origin"] == "llm"
    assert out["steps"][0]["ai"] == {
        "what": "1 番目の関数が働きます。",
        "why": "入口を薄く保つためです。",
        "tip": "",
    }
    # 共通の部品も、初めて出てくるこの章で説明する
    assert next(s for s in out["steps"] if s["status"] == "shared")["ai"]["what"]
    intro = next(x for x in c.chapters if x.kind == "intro")
    head = uc.attach(
        {"id": "intro", "kind": "intro", "steps": []},
        intro,
        store,
        repo=REPO,
        read=_read,
        code_map=code_map,
    )
    assert head["ai"]["product"]["purpose"] == "品物と注文を扱う Web API です。"
    assert head["ai"]["use_cases"][0]["chapter"]  # 使い方から機能の章へつなぐ
    store.set_consent(REPO, False)
    again = uc.attach(view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert "ai" not in again


def test_長い章は_頼む数の上限ごとに分けて_全部のステップに文を付ける(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    """1 章で頼む数（MAX_ASKED）を超えたステップも、続きとして頼む（Issue #261）。"""
    monkeypatch.setattr(uc, "MAX_ASKED", 1)
    uc._wanted_seen.clear()
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeNarrator()
    _narrate(code_map, model, store)
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    more = [r for r in model.runs if r["task"]["kind"] == "chapter_more"]
    mine = [r for r in more if r["task"]["entry"] == ch.entry]
    assert mine and all(len(r["task"]["asked"]) == 1 for r in mine)
    view = {
        "id": ch.id,
        "kind": "feature",
        "steps": [{"order": s.order, "status": s.status} for s in ch.steps],
    }
    out = uc.attach(
        view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader(), code_map=code_map
    )
    explain = [s for s in out["steps"] if s["status"] == "explain"]
    assert len(explain) > 1
    assert all("what" in s.get("ai", {}) for s in explain)
    # 全部そろって、できた章に数える。もう一度作っても頼み直さない
    got = uc.written(code_map, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert got["done"] == got["total"]
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert again.runs == []
    uc._wanted_seen.clear()


def test_長い章の続きが欠けていたら_できた章に数えない(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uc, "MAX_ASKED", 1)
    uc._wanted_seen.clear()
    store = MemoryInsightStore()
    _narrate(code_map, FakeNarrator(), store)
    for kind, key in list(store._items):
        if kind == "chapter_more":
            del store._items[(kind, key)]
            break
    got = uc.written(code_map, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert got["done"] == got["total"] - 1
    uc._wanted_seen.clear()


def test_無い名前を書いたら_誤りを添えて1回頼み直す(code_map: CodeMap) -> None:
    model = FakeNarrator(broken_once=True)
    _narrate(code_map, model, MemoryInsightStore())
    feats = [ch for ch in course(code_map).chapters if ch.kind == "feature"]
    assert len(chapter_runs(model)) == len(feats) + 1
    assert "ghost" in chapter_runs(model)[1]["prompt"]


def test_同じ中身なら使い回し_LLM_を呼ばない(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    _narrate(code_map, FakeNarrator(), store)
    again = FakeNarrator()
    got = _narrate(code_map, again, store)
    assert again.runs == [] and got["reused"] == got["chapters"] + 1


def test_頼む前に_使い回す・書き直す・初めて書くの内訳を知らせる(code_map: CodeMap) -> None:
    """数が戻って見えても、なぜ作り直すのかが分かるように（Issue #204）。"""
    store = MemoryInsightStore()

    def run() -> list[dict[str, int]]:
        plans: list[dict[str, int]] = []
        asyncio.run(
            uc.narrate(
                code_map,
                FakeNarrator(),
                store,
                {},
                repo=REPO,
                read=_read,
                scopes=TreeSitterScopeReader(),
                on_plan=plans.append,
            )
        )
        return plans

    first = run()
    n = first[0]["new"]
    assert first == [{"reused": 0, "rewrite": 0, "new": n}] and n >= 2
    assert run() == [{"reused": n, "rewrite": 0, "new": 0}]
    key = next(k for (kind, k) in store._items if kind == "chapter")
    store.put("chapter", key, "old-digest", {"v": 0})  # 材料が変わった章
    assert run() == [{"reused": n - 1, "rewrite": 1, "new": 0}]


def test_残す章の解説には_章の題と各ステップの関数も入れる(code_map: CodeMap) -> None:
    """DuckDB で表として読むとき、ステップの行で関数が分かるように（Issue #208）。"""
    store = MemoryInsightStore()
    _narrate(code_map, FakeNarrator(), store)
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    key = f"{REPO}\0chapter:{ch.entry}"
    payload = next(
        v for (kind, k), (_d, v) in store._items.items() if kind == "chapter" and k == key
    )
    assert payload["title"] == "POST /orders"
    by_order = {s.order: s.node_id for s in ch.steps}
    assert payload["steps"] and all(s["node_id"] == by_order[s["step"]] for s in payload["steps"])


def test_前に残した章の解説にも_頼み直さずに題と関数を足す(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    _narrate(code_map, FakeNarrator(), store)
    for (kind, k), (d, v) in list(store._items.items()):
        if kind == "chapter":
            v.pop("title")
            for st in v["steps"]:
                st.pop("node_id")
            store.put(kind, k, d, v)
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert again.runs == []
    chapters = [v for (kind, _k), (_d, v) in store._items.items() if kind == "chapter"]
    assert chapters and all("title" in v for v in chapters)
    assert all(st["node_id"] for v in chapters for st in v["steps"])


def test_今の教科書に無い章の解説は消す(code_map: CodeMap) -> None:
    """章の分け方を変えた後に、前の章の解説が残らないように（Issue #210）。"""
    store = MemoryInsightStore()
    store.put("chapter", f"{REPO}\0chapter:gone.func", "d", {"intro": "古い"})
    store.put("chapter", "other\0chapter:gone.func", "d", {"intro": "ほかのリポジトリ"})
    _narrate(code_map, FakeNarrator(), store)
    assert not store.has("chapter", f"{REPO}\0chapter:gone.func")
    assert store.has("chapter", "other\0chapter:gone.func")
    assert any(kind == "chapter" for (kind, _k) in store._items)


def test_できた章の数を数える(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    scopes = TreeSitterScopeReader()
    feats = [ch for ch in course(code_map).chapters if ch.kind == "feature"]
    total = len(feats) + 1  # 本の前半と機能の章
    assert uc.written(code_map, store, repo=REPO, read=_read, scopes=scopes) == {
        "done": 0,
        "total": total,
    }

    class FailsOnce(FakeNarrator):
        """機能の章の 2 つ目で落ちる（サーバーが途中で止まったのと同じ）。"""

        chapters = 0

        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
            if task["kind"] == "chapter":
                self.chapters += 1
                if self.chapters == 2:
                    raise LlmFailed("止まった")
            return await super().run(**kw)

    with pytest.raises(LlmFailed):
        asyncio.run(
            uc.narrate(code_map, FailsOnce(), store, {}, repo=REPO, read=_read, scopes=scopes)
        )
    # 落ちた 1 章のほかは作り終えて残る
    assert uc.written(code_map, store, repo=REPO, read=_read, scopes=scopes) == {
        "done": total - 1,
        "total": total,
    }
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert len(again.runs) == 1  # 続きは、足りない章だけを頼む
    assert uc.written(code_map, store, repo=REPO, read=_read, scopes=scopes) == {
        "done": total,
        "total": total,
    }
    # ソースを送らない形で作ったものとは別に数える
    assert uc.written(code_map, store, repo=REPO, read=None, scopes=scopes)["done"] == 0


def test_同じ地図なら_できた章を数えるのに_2_回目はソースを読まない(code_map: CodeMap) -> None:
    """章を開くたびに数え直すので、読む所を覚えておく（Issue #218）。"""
    store = MemoryInsightStore()
    scopes = TreeSitterScopeReader()
    reads: list[str] = []

    def counting(path: str) -> str:
        reads.append(path)
        return _read(path)

    first = uc.written(code_map, store, repo=REPO, read=counting, scopes=scopes)
    assert reads
    reads.clear()
    assert uc.written(code_map, store, repo=REPO, read=counting, scopes=scopes) == first
    assert reads == []
    # ソースを送らない形は別に数える
    assert uc.written(code_map, store, repo=REPO, read=None, scopes=scopes)["done"] == 0


def test_DB_の移行の章は_まとめた入口を両方渡す(code_map: CodeMap) -> None:
    from tansaku.domain.map import EntryPoint, Node, NodeKind

    def fn(i: str) -> Node:
        return Node(id=i, kind=NodeKind.FUNCTION, name=i.split(".")[-1], path="m/v1.py")

    m = replace(
        code_map,
        nodes=[*code_map.nodes, fn("m.v1.upgrade"), fn("m.v1.downgrade")],
        entry_points=[
            *code_map.entry_points,
            EntryPoint("m.v1.upgrade", "alembic", "migration"),
            EntryPoint("m.v1.downgrade", "alembic", "migration"),
        ],
    )
    c = course(m)
    ch = next(x for x in c.chapters if x.title == "migration v1")
    pack = uc.chapter_pack(ch, None, None)
    assert pack["entries"] == ["m.v1.upgrade", "m.v1.downgrade"]
    book = uc.book_pack(m, c, None, {})
    ids = {e["id"] for e in book["entries"]}
    assert {"m.v1.upgrade", "m.v1.downgrade"} <= ids


def test_ほかの章で説明したステップにも_ソースと出口を添えて頼む(code_map: CodeMap) -> None:
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title.startswith("main"))
    pack = uc.chapter_pack(ch, _read, TreeSitterScopeReader())
    find = next(s for s in pack["steps"] if s["id"] == "sample_app.services.items.find")
    assert find["status"] == "explained"
    assert find["source"].startswith("4|")  # 中身を見て、流れの中で一言触れられるように
    assert find["exits"]
    assert find["explained_in"]  # どの章で説明したか
    no_src = uc.chapter_pack(ch, None, TreeSitterScopeReader())
    assert "source" not in next(s for s in no_src["steps"] if s["status"] == "explained")


def test_入口に直接付いた依存を_guards_として渡す(code_map: CodeMap) -> None:
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    pack = uc.chapter_pack(ch, _read, TreeSitterScopeReader())
    assert pack["guards"] == ["sample_app.db.get_db"]
    health = next(x for x in c.chapters if x.kind == "feature" and x.title == "GET /health")
    assert uc.chapter_pack(health, _read, TreeSitterScopeReader())["guards"] == []


def test_ほかの章で説明したステップには_その章の説明の1文目を付ける(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _narrate(code_map, FakeNarrator(), store)
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title.startswith("main"))
    items = next(x for x in c.chapters if x.kind == "feature" and x.title.startswith("GET /items"))
    view = {
        "id": ch.id,
        "kind": "feature",
        "steps": [{"order": s.order, "status": s.status, "ref": s.ref} for s in ch.steps],
    }
    out = uc.attach(
        view, ch, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader(), code_map=code_map
    )
    step = next(s for s in out["steps"] if s["status"] == "explained")
    assert step["ref"] == items.id
    assert step["ai"] == {"recap": "2 番目の関数の要点です。"}  # 何をするかの 1 文


def test_頼み方の文に_歩_版_を使わない() -> None:
    """無理な和語を AI に見せない。見せると AI の文にも出る（Issue #187）。"""
    from tansaku.application.usecases import architect_prompt, narrator_prompt

    texts = [
        narrator_prompt.SYSTEM,
        narrator_prompt.STYLE,
        narrator_prompt.CHAPTER_RULES,
        narrator_prompt.BOOK_RULES,
        narrator_prompt.EXAMPLE_STEP,
        architect_prompt.SYSTEM,
    ]
    for t in texts:
        for w in ("歩", "版"):
            assert w not in t.replace("歩」", "").replace("版」", ""), (w, t[:40])


class SlowNarrator(FakeNarrator):
    """少し待ってから答える偽物。同時に頼まれている数の最大を覚える。"""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0
        self.most = 0

    async def run(self, **kw: Any) -> dict[str, Any]:
        self.now += 1
        self.most = max(self.most, self.now)
        await asyncio.sleep(0.01)
        try:
            return await super().run(**kw)
        finally:
            self.now -= 1


def test_章の文は一斉に頼み_知らせは終わった順に数える(code_map: CodeMap) -> None:
    from tansaku.domain.map import EntryPoint, Node, NodeKind

    # 機能の章を増やす（入口ごとに 1 章）
    extra = [f"m.cmd{i}" for i in range(8)]
    m = replace(
        code_map,
        nodes=[
            *code_map.nodes,
            *(Node(id=i, kind=NodeKind.FUNCTION, name=i, path="m.py") for i in extra),
        ],
        entry_points=[*code_map.entry_points, *(EntryPoint(i, "typer", "command") for i in extra)],
    )
    model = SlowNarrator()
    seen: list[tuple[int, int]] = []
    asyncio.run(
        uc.narrate(
            m,
            model,
            MemoryInsightStore(),
            {},
            repo=REPO,
            read=None,
            scopes=None,
            on_chapter=lambda i, n: seen.append((i, n)),
        )
    )
    total = len([ch for ch in course(m).chapters if ch.kind == "feature"]) + 1
    assert model.most > 8  # 8 つで頭打ちにしない（Issue #268）
    assert seen == [(i, total) for i in range(1, total + 1)]


def test_渡したソースにそのまま出てくる名前は_本当にある名前とみなす(code_map: CodeMap) -> None:
    c = course(code_map)
    ch = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    pack = uc.chapter_pack(ch, _read, TreeSitterScopeReader())
    known = uc.known_for(pack, {"sample_app.main.create_order"})
    assert "sample_app.main.create_order" in known
    assert "payload" in known  # 引数の名前。地図の点ではないが、ソースにある
    assert "ghost" not in known
    assert "payload" not in uc.known_for(uc.chapter_pack(ch, None, None), set())


def test_共通の部品は_初めて出てくる章でだけ説明を頼み_後の章では要点を出す(
    code_map: CodeMap,
) -> None:
    c = course(code_map)
    orders = next(x for x in c.chapters if x.kind == "feature" and x.title == "POST /orders")
    items = next(x for x in c.chapters if x.kind == "feature" and x.title.startswith("GET /items"))

    def log_in(ch: Any) -> Any:
        return next(s for s in ch.steps if s.node_id == "sample_app.util.log")

    first = uc.chapter_pack(orders, _read, TreeSitterScopeReader(), course_=c)
    later = uc.chapter_pack(items, _read, TreeSitterScopeReader(), course_=c)
    assert log_in(orders).order in first["asked"]
    assert log_in(items).order not in later["asked"]
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _narrate(code_map, FakeNarrator(), store)
    view = {
        "id": items.id,
        "kind": "feature",
        "steps": [{"order": s.order, "status": s.status, "ref": s.ref} for s in items.steps],
    }
    out = uc.attach(
        view, items, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader(), code_map=code_map
    )
    step = next(s for s in out["steps"] if s["order"] == log_in(items).order)
    assert step["ai"] == {"recap": f"{log_in(orders).order} 番目の関数の要点です。"}


def test_Python_の組み込みの名前は_本当にある名前とみなす() -> None:
    known = uc.known_for({"steps": []}, set())
    assert "AssertionError" in known and "len" in known
    assert "ghost" not in known


def test_作り直しの間は_前のバージョンの解説を画面に出す() -> None:
    # Issue #255・#259：頼み方のバージョンを上げても、画面の解説は消さない。作り直しはする
    from tansaku.adapters.store.memory import MemoryInsightStore
    from tansaku.application.usecases import narrator as NR

    store = MemoryInsightStore()
    pack = {"asked": [1], "steps": []}
    old = NR._digest_for(pack, True, "narrator-7")
    store.put("chapter", "r\0chapter:e", old, {"intro": "前の解説です。"})
    now = NR._digest(pack, True)
    assert now != old
    assert NR._shown(store, "chapter", "r\0chapter:e", now) == {"intro": "前の解説です。"}
    assert NR._get(store, "chapter", "r\0chapter:e", now) is None  # 作り直す
    store.put("chapter", "r\0chapter:e", now, {"intro": "新しい解説です。"})
    assert NR._shown(store, "chapter", "r\0chapter:e", now) == {"intro": "新しい解説です。"}


def test_章の並びが変わって説明した章の_id_がずれても_指紋は変わらない() -> None:
    # Issue #261：explained_in は章の並びの番号。並びを変えると、どの章も作り直しになっていた
    pack = {"asked": [1], "steps": [{"step": 2, "status": "explained", "explained_in": "f8"}]}
    moved = {"asked": [1], "steps": [{"step": 2, "status": "explained", "explained_in": "f7"}]}
    assert uc._digest(pack, True) == uc._digest(moved, True)
    # 前のバージョンの指紋は、前と同じ作り方のまま（残っている文を画面に出すため）
    assert uc._digest_for(pack, True, "narrator-8") != uc._digest_for(moved, True, "narrator-8")


def test_上に行が足されて行番号がずれただけなら_指紋は変わらない() -> None:
    # Issue #265：ソースに付ける行番号は、上のほうに 1 行足すだけでずれる。中身が同じなら作り直さない
    pack = {"asked": [1], "steps": [{"step": 1, "source": "10|def f():\n11|    return 1"}]}
    moved = {"asked": [1], "steps": [{"step": 1, "source": "11|def f():\n12|    return 1"}]}
    changed = {"asked": [1], "steps": [{"step": 1, "source": "11|def f():\n12|    return 2"}]}
    assert uc._digest(pack, True) == uc._digest(moved, True)
    assert uc._digest(pack, True) != uc._digest(changed, True)


def test_行番号を入れた前の指紋の解説も_頼み直さずに使い_新しい指紋で残し直す(
    code_map: CodeMap,
) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _narrate(code_map, FakeNarrator(), store)
    # 前の指紋（行番号入り）で残っていたことにする
    for (kind, key), (digest, payload) in list(store._items.items()):
        if kind in ("book", "chapter"):
            old = uc._LEGACY.get(digest)
            assert old is not None and old != digest
            store._items[(kind, key)] = (old, payload)
    got = uc.written(code_map, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert got["done"] == got["total"]
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert again.runs == []
    assert all(
        d not in uc._LEGACY.values() for (k, _), (d, _) in store._items.items() if k == "chapter"
    )


def test_使う定義を足しても_作り直しの間は前のバージョンの解説を出す() -> None:
    # Issue #267：材料に definitions を足した。前のバージョンの指紋は、足す前の材料で作る
    store = MemoryInsightStore()
    before = {"asked": [1], "steps": [{"step": 1, "source": "1|def f(): ..."}]}
    after = {**before, "definitions": [{"id": "m.Order", "source": "3|class Order: ..."}]}
    old = uc._digest_for(before, True, "narrator-9")
    store.put("chapter", "r\0chapter:e", old, {"intro": "前の解説です。"})
    now = uc._digest(after, True)
    assert uc._get(store, "chapter", "r\0chapter:e", now) is None
    assert uc._shown(store, "chapter", "r\0chapter:e", now) == {"intro": "前の解説です。"}


def test_親クラスと別名を足しても_前のバージョンの解説を出す() -> None:
    # Issue #270：narrator-10 の指紋は、親クラス・別名（via の付いた定義）を足す前の材料で作る
    store = MemoryInsightStore()
    cls = {"id": "m.User", "source": "1|class User(Base): ..."}
    before = {"asked": [1], "steps": [], "definitions": [cls]}
    after = {
        **before,
        "definitions": [cls, {"id": "m.Base", "source": "9|class Base: ...", "via": "base"}],
    }
    old = uc._digest_for(before, True, "narrator-10")
    store.put("chapter", "r\0chapter:e", old, {"intro": "前の解説です。"})
    now = uc._digest(after, True)
    assert uc._shown(store, "chapter", "r\0chapter:e", now) == {"intro": "前の解説です。"}


def test_材料が変わっても_書き直しの間は前の解説を出す() -> None:
    # Issue #274：前のバージョンの指紋が今の材料では作れなくても、画面からは消さない
    from tansaku.adapters.store.memory import MemoryInsightStore
    from tansaku.application.usecases import narrator as NR

    store = MemoryInsightStore()
    store.put("chapter", "r\0chapter:e", "材料が違うときの指紋", {"intro": "前の解説です。"})
    now = NR._digest({"asked": [1], "steps": []}, True)
    assert NR._get(store, "chapter", "r\0chapter:e", now) is None  # 作り直す
    assert NR._shown(store, "chapter", "r\0chapter:e", now) == {"intro": "前の解説です。"}


def test_章の材料に_通るモジュールの役目を入れ_指紋には入れない(code_map: CodeMap) -> None:
    # Issue #268：第 1 段（モジュールの解説）の結果を、第 2 段（章）の材料にする
    roles = {"sample_app.main": "受け口です。", "sample_app.services.orders": "注文を扱います。"}
    model = FakeNarrator()
    store = MemoryInsightStore()
    asyncio.run(
        uc.narrate(
            code_map,
            model,
            store,
            {},
            repo=REPO,
            read=_read,
            scopes=TreeSitterScopeReader(),
            roles=roles,
        )
    )
    task = next(r["task"] for r in model.runs if r["task"].get("chapter") == "POST /orders")
    assert task["modules"] == [
        {"id": "sample_app.main", "role": "受け口です。"},
        {"id": "sample_app.services.orders", "role": "注文を扱います。"},
    ]
    uc._wanted_seen.clear()
    got = uc.written(code_map, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())
    assert got["done"] == got["total"]


def test_通常章でも依存が空なら公開と推測せず材料の指紋は保つ() -> None:
    step = Step(1, "pkg.f", "function", 0, None, 0, "f.py", 1, 2, "explain")
    ch = Chapter("x", 1, "feature", "例", entry="pkg.f", steps=[step])
    pack = uc.chapter_parts(ch, None, None)[0]
    prompt = P.prompt(P.CHAPTER_RULES + "\n\n" + P.EXAMPLE_STEP, pack, [])
    assert "空でも公開と判断しない" in prompt
    assert uc._digest(pack, False) == "356442ccdc334ff979c2e2e7436d93cf"


def test_巨大章の全パートと再試行と再開(code_map: CodeMap, monkeypatch: pytest.MonkeyPatch) -> None:
    def name(i: int) -> str:
        return (
            "synthetic.application.services.order_processing.internal.handlers.OrderService.process_order_"
            + str(i)
        )

    statuses = ["explain"] * 599 + ["shared"] * 496 + ["repeat"] * 425 + ["explained"] * 387
    steps = [
        Step(
            i,
            name(i if status != "repeat" else i - 1095),
            "function" if i <= 1731 else "class",
            0 if i == 1 else 1 if i <= 3 else 2,
            None if i == 1 else name(1 if i <= 3 else 3),
            3,
            "demo.py",
            1,
            4,
            status,
            edge="depends" if i == 2 else "calls",
        )
        for i, status in enumerate(statuses, 1)
    ]
    ch = Chapter(
        "big",
        114,
        "feature",
        "注文",
        entry=name(1),
        steps=steps,
        entries=[code_map.entry_points[0].node_id],
    )
    original = course(code_map)
    ordinary = [
        replace(
            ch,
            id=f"normal{i}",
            order=i,
            entry=f"pkg.f{i}",
            steps=[replace(steps[0], node_id=f"pkg.f{i}")],
        )
        for i in range(1, 114)
    ]
    c = replace(original, chapters=[x for x in original.chapters if x.kind != "feature"] + ordinary)
    monkeypatch.setattr(uc, "course", lambda _: c)

    def read(path: str) -> str:
        if path != "demo.py":
            raise KeyError(path)
        return (
            "def handle(注文):\n    if 注文.承認済み:\n        return 保存(注文)\n    return None"
        )

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    previous = FakeNarrator()
    _narrate(code_map, previous, store, read)
    assert len(chapter_runs(previous)) == 113
    c = replace(c, chapters=[*c.chapters, ch])
    model = FakeNarrator(broken_once=True)
    stats = _narrate(code_map, model, store, read)
    assert stats["reused"] == 114  # 本の前半と保存済みの113章
    runs = [r for r in model.runs if r["task"]["kind"] != "book"]
    sizes = [len(r["prompt"].encode()) for r in runs]
    print("送信バイト数", sizes, "最大", max(sizes))
    assert max(sizes) <= 512_000
    assert stats["retried"] == 1
    tasks = [r["task"] for r in runs if "前の答えには" not in r["prompt"]]
    tasks.sort(key=lambda t: t.get("part", 1))
    expected = list(range(1, 1096))
    assert [i for t in tasks for i in t["asked"]] == expected
    assert len(tasks) == 28 and len(runs) == 29
    assert tasks[0]["outcomes"][-1][0] == 1731
    for task in tasks:
        assert len(task["outline"]) == 1907
        for row, step in zip(task["outline"], steps, strict=True):
            n, node, depth, via, status, kind, edge, condition = row
            assert (n, task["ids"][node], depth, status, kind, edge) == (
                step.order,
                step.node_id,
                step.depth,
                step.status,
                step.kind,
                step.edge,
            )
            assert (task["ids"][via] if via is not None else None) == step.via
            if step.via:
                assert "承認済み" in task["conditions"][condition]
        assert task["guards"] == [name(2)]
        details = {s["step"]: s for s in task["steps"]}
        assert "承認済み" in details[2]["source"]
        assert all("承認済み" in details[i]["source"] for i in task["asked"])
        assert "承認済み" in details[task["asked"][-1]]["branch"]
    scopes = TreeSitterScopeReader()
    saved = uc._saved_steps(ch, store, REPO, read, scopes, c, code_map)
    assert saved and [s["step"] for s in saved["steps"]] == expected
    assert [s["node_id"] for s in saved["steps"]] == [name(i) for i in expected]
    key = uc._more_key(REPO, name(1), 2)
    # 分け直す前の続きに前パートと同じ番号があっても、表示に混ぜない。
    store.put("chapter_more", key, "old", {"steps": [{"step": 1, "node_id": name(1)}]})
    partial = uc._saved_steps(ch, store, REPO, read, scopes, c, code_map)
    assert partial and [s["step"] for s in partial["steps"]] == expected[:40] + expected[80:]
    assert uc.written(code_map, store, repo=REPO, read=read, scopes=scopes)["done"] == 114
    again = FakeNarrator()
    _narrate(code_map, again, store, read)
    assert [r["task"] for r in again.runs] == [tasks[1]]
    assert uc.written(code_map, store, repo=REPO, read=read, scopes=scopes)["done"] == 115
    uc._wanted_seen.clear()


def test_本文が大きければ40件未満でも順に分割して型を残す(code_map: CodeMap) -> None:
    steps = [
        Step(i, "sample_app.main.create_order", "function", 0, None, 0, "f.py", 1, 1, "explain")
        for i in range(1, 9)
    ]
    ch = Chapter("x", 1, "feature", "例", entry="pkg.f1", steps=steps)
    body = "OrderService() #" + "字" * 40000

    def read(path: str) -> str:
        return body if path == "f.py" else _read(path)

    packs = uc.chapter_parts(ch, read, None, code_map=code_map)
    assert len(packs) > 1
    assert [i for p in packs for i in p["asked"]] == list(range(1, 9))
    assert [p.get("part", 1) for p in packs] == list(range(1, len(packs) + 1))
    for p in packs:
        assert all(s["source"] == "1|" + body for s in p["steps"] if s["step"] in p["asked"])
        assert "class OrderService" in p["definitions"][0]["source"]
        retry = P.prompt(P.chapter_rules(p["kind"] == "chapter"), p, ["指摘" * 10000])
        assert len(retry.encode()) <= 512_000 and "指摘" in retry
        assert json.loads(retry.split(uc.TASK_MARK)[1]) == p


def test_分割不能の本文は送信前に日本語で知らせる() -> None:
    step = Step(1, "pkg.f", "function", 0, None, 0, "f.py", 1, 1, "explain")
    ch = Chapter("x", 1, "feature", "例", entry="pkg.f", steps=[step])
    pack = uc.chapter_parts(ch, lambda _: "字" * 200000, None)[0]
    model = FakeNarrator()
    with pytest.raises(LlmFailed, match="章.*送信.*上限") as caught:
        asyncio.run(
            uc._ask(
                Pool(),
                model,
                {},
                P.CHAPTER_RULES,
                pack,
                P.chapter_schema(),
                lambda raw, final: Checked(),
            )
        )
    assert caught.value.code == "input_too_large"
    assert not model.runs


def test_巨大な章でも同意なしで本文や型を送らない(code_map: CodeMap) -> None:
    steps = [
        Step(
            i,
            "pkg." + "long_name." * 12 + str(i),
            "function",
            1,
            "入口",
            1,
            "x",
            1,
            10,
            "explain" if i == 1 else "explained",
        )
        for i in range(1, 2100)
    ]
    ch = Chapter("x", 1, "feature", "例", entry="入口", steps=steps)
    pack = uc.chapter_parts(ch, None, None, code_map=code_map)[0]
    assert len(pack["outline"]) == len(steps)
    assert not uc._sources(pack) and "definitions" not in pack
    prompt = P.prompt(P.chapter_rules(True), pack, [])
    assert len(prompt.encode()) <= 512_000


def test_上限ぎりぎりでも再試行の指摘を含める() -> None:
    task: dict[str, Any] = {
        "kind": "chapter_more",
        "asked": [1],
        "steps": [{"step": 1, "source": ""}],
    }
    rules = P.chapter_rules(False)
    task["steps"][0]["source"] = "a" * (512_000 - len(P.prompt(rules, task, []).encode()))
    retry = P.prompt(rules, task, ["要修正" * 10000])
    assert len(retry.encode()) <= 512_000 and "要修正" in retry
    assert json.loads(retry.split(uc.TASK_MARK)[1]) == task


def test_辞書だけでも大きいときは共通の修飾名を共有する() -> None:
    prefix = "very_long_namespace." * 50
    steps = [
        Step(
            i,
            prefix + str(i),
            "function",
            1,
            "入口",
            1,
            "x",
            1,
            10,
            "explain" if i == 1 else "explained",
        )
        for i in range(1, 601)
    ]
    pack = uc.chapter_parts(
        Chapter("x", 1, "feature", "例", entry="入口", steps=steps), None, None
    )[0]
    assert len(P.prompt(P.chapter_rules(True), pack, []).encode()) <= 512_000
    assert len(pack["outline"]) == 600
    for row, step in zip(pack["outline"], steps, strict=True):
        module, name = pack["ids"][row[1]]
        assert pack["prefixes"][module] + name == step.node_id


@pytest.mark.parametrize("head", [["Z", "A"], [], None])
def test_分割章の未確認名は表示するパート順に一度だけ返す(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch, head: list[str] | None
) -> None:
    monkeypatch.setattr(uc, "MAX_ASKED", 1)
    steps = [
        Step(i, f"f{i}", "function", 0, None, 1, "demo.py", 1, 1, "explain") for i in range(1, 7)
    ]
    ch = Chapter("demo", 1, "feature", "例", entry="f1", steps=steps)
    store = MemoryInsightStore()
    key = uc._key(REPO, "chapter:f1")
    first: dict[str, Any] = {"steps": [{"step": 1}]}
    if head is not None:
        first["unverified"] = head
    store.put("chapter", key, "old", first)

    def more(part: int, step: int, node: str, names: list[str]) -> None:
        store.put(
            "chapter_more",
            uc._more_key(REPO, "f1", part),
            "old",
            {"steps": [{"step": step, "node_id": node}], "unverified": names},
        )

    more(2, 2, "f2", ["B", "A", "B"])
    more(3, 2, "f2", ["範囲外"])
    more(4, 4, "old", ["別の関数"])
    # 5 は未保存。6 は node_id がない旧形式。
    store.put(
        "chapter_more",
        uc._more_key(REPO, "f1", 6),
        "old",
        {"steps": [{"step": 6}], "unverified": ["B", "C"]},
    )
    saved = uc._saved_steps(ch, store, REPO, None, None, course(code_map), code_map)
    assert saved and [s["step"] for s in saved["steps"]] == [1, 2, 6]
    assert saved["unverified"] == (["Z", "A", "B", "C"] if head else ["B", "A", "C"])
    assert store.latest("chapter", key) == first

    single = uc._saved_steps(
        replace(ch, steps=steps[:1]), store, REPO, None, None, course(code_map)
    )
    assert single and single.get("unverified", []) == (head or [])


@pytest.fixture
def chapter_repo(monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(uc, "MAX_ASKED", 1)
    return SAMPLE.parent / "chapter_parts"


def test_18分割の途中と再試行と保存済みからの再開(chapter_repo: Path) -> None:
    m = index(chapter_repo)
    store = MemoryInsightStore()
    seen: list[list[dict[str, Any]]] = []
    counts: list[int] = []

    class Interrupted(FakeNarrator):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
            await asyncio.sleep(0)
            if task.get("part") == 9:
                await asyncio.sleep(0)
                raise LlmFailed("中断")
            return await super().run(**kw)

    def run(model: FakeNarrator) -> dict[str, int]:
        return asyncio.run(
            uc.narrate(
                m,
                model,
                store,
                {},
                repo=REPO,
                read=None,
                scopes=None,
                on_parts=lambda i, n, rows: seen.append(rows),
                on_chapter=lambda i, n: counts.append(i),
            )
        )

    interrupted = Interrupted(broken_once=True)
    with pytest.raises(LlmFailed):
        run(interrupted)
    assert len(chapter_runs(interrupted)) == 3  # 2 章の先頭と再試行 1 回
    assert counts == [1, 2]
    assert seen[-1] == []
    assert any(len(rows) == 2 for rows in seen)
    long = [r["done"] for rows in seen for r in rows if r["title"] == "GET /long"]
    assert sorted(set(long)) == list(range(18))
    seen.clear()
    counts.clear()
    assert run(FakeNarrator())["asked"] == 1
    assert next(rows for rows in seen if rows)[0]["done"] == 17
    assert seen[-1] == []
    assert counts == [1, 2, 3]


def test_保存できない答えは章の完了に含めない(chapter_repo: Path) -> None:
    class Invalid(FakeNarrator):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
            if task.get("part") == 3:
                return {}
            return await super().run(**kw)

    code_map = index(chapter_repo)
    store = MemoryInsightStore()
    counts: list[int] = []

    def run(model: FakeNarrator) -> None:
        asyncio.run(
            uc.narrate(
                code_map,
                model,
                store,
                {},
                repo=REPO,
                read=None,
                scopes=None,
                on_chapter=lambda i, n: counts.append(i),
            )
        )

    run(Invalid())
    assert counts == [1, 2]
    counts.clear()
    resumed = FakeNarrator()
    run(resumed)
    assert [r["task"].get("part") for r in resumed.runs] == [3]
    assert counts == [1, 2, 3]


@pytest.mark.parametrize("part", [1, 2])
def test_空の保存済みパートは進捗に含めずその回だけ再生成する(
    chapter_repo: Path, part: int
) -> None:
    m = index(chapter_repo)
    store = MemoryInsightStore()
    progress: list[dict[str, Any]] = []

    def run(model: FakeNarrator) -> None:
        asyncio.run(
            uc.narrate(
                m,
                model,
                store,
                {},
                repo=REPO,
                read=None,
                scopes=None,
                on_parts=lambda i, n, rows: progress.extend(rows),
            )
        )

    run(FakeNarrator())
    kind = "chapter" if part == 1 else "chapter_more"
    key = (
        uc._key(REPO, "chapter:main.long_route")
        if part == 1
        else uc._more_key(REPO, "main.long_route", part)
    )
    digest, payload = store._items[kind, key]
    store.put(kind, key, digest, {**payload, "steps": []})
    assert uc.written(m, store, repo=REPO, read=None, scopes=None) == {"done": 2, "total": 3}
    progress.clear()
    resumed = FakeNarrator()
    run(resumed)
    assert [(r["task"]["kind"], r["task"]["asked"]) for r in resumed.runs] == [(kind, [part])]
    assert (progress[0]["done"], progress[0]["total"]) == (17, 18)
    assert uc.written(m, store, repo=REPO, read=None, scopes=None) == {"done": 3, "total": 3}


def test_行番号入りの指紋で残った空の解説は表示しても移行しない() -> None:
    store = MemoryInsightStore()
    key = uc._key(REPO, "chapter:main.run")
    pack = {"asked": [1], "steps": [{"step": 1, "source": "1|def run(): ..."}]}
    digest = uc._digest(pack, True)
    old = uc._LEGACY[digest]
    assert old != digest
    payload = {"intro": "以前の導入です。", "steps": []}
    store.put("chapter", key, old, payload)
    assert uc._keep(store, "chapter", key, digest, [1]) is None
    assert store.get("chapter", key, digest) is None
    assert store.get("chapter", key, old) == payload
    assert uc._shown(store, "chapter", key, digest) == payload


def test_解説対象がない章は送信せず完了に数える(
    chapter_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = index(chapter_repo)
    original = course(m)
    chapters = [replace(ch, steps=[]) if ch.kind == "feature" else ch for ch in original.chapters]
    monkeypatch.setattr(uc, "course", lambda _: replace(original, chapters=chapters))
    store = MemoryInsightStore()
    model = FakeNarrator()
    asyncio.run(uc.narrate(m, model, store, {}, repo=REPO, read=None, scopes=None))
    assert [r["task"]["kind"] for r in model.runs] == ["book"]
    assert uc.written(m, store, repo=REPO, read=None, scopes=None) == {"done": 3, "total": 3}


@pytest.mark.parametrize("target", ["_", "value, _", "(value, [_, rest])", "_, *rest"])
def test_同じ関数の代入先の下線は章と続きの両方で確認できる(target: str) -> None:
    source = f"12|    async def load(self):\n13|        {target} = read()"
    pack = {"asked": [7], "steps": [{"step": 7, "source": source}]}
    raw = chapter_answer(pack, False)
    raw["steps"][0]["what"] = "`_` に値を受け取ります。"
    known = uc.known_for(pack, set(), TreeSitterScopeReader())
    for check in (N.check_chapter, N.check_more):
        got = check(raw, [7], known, final=False)
        assert got.value is not None, got.problems
        assert not got.unverified


@pytest.mark.parametrize(
    "body",
    [
        "# _ = read()\n    pass",
        "text = '_ = read()'",
        "_part = read()",
        "obj._ = read()",
        "return _",
        "def inner():\n        _ = read()",
        "class Nested:\n        _ = read()",
        "return [x for _ in items]",
        "global _\n    _ = read()",
        "nonlocal _\n    _ = read()",
        "_: int",
        "",
    ],
)
def test_下線のローカル束縛がなければ未確認(body: str) -> None:
    pack = {
        "asked": [1],
        "readme": "_ = 1",
        "steps": [{"step": 1, "source": f"def f():\n    {body}"}],
    }
    raw = chapter_answer(pack, False)
    raw["steps"][0]["summary"] = "`_` に入れます。"
    known = uc.known_for(pack, set(), TreeSitterScopeReader())
    assert N.check_chapter(raw, [1], known, final=True).unverified == ["_"]


def test_下線は回答順によらず束縛のあるステップだけで認める() -> None:
    pack = {
        "asked": [3, 8],
        "steps": [
            {"step": 3, "source": "1|def first():\n2|    _, x = pair()"},
            {"step": 8, "source": "5|def second():\n6|    return 1"},
        ],
    }
    raw = chapter_answer(pack, False)
    first, second = raw["steps"]
    raw["steps"].reverse()
    known = uc.known_for(pack, set(), TreeSitterScopeReader())
    first["tip"] = "`_` は使いません。"
    assert N.check_chapter(raw, [3, 8], known, final=False).value is not None
    second["why"] = "`_` は使いません。"
    got = N.check_chapter(raw, [3, 8], known, final=False)
    assert got.value is None and got.unverified == ["_"]
    assert "steps[1].why" in got.problems[0]
    second["why"] = ""
    raw["intro"] = "`_` に入れます。"
    assert N.check_chapter(raw, [3, 8], known, final=True).unverified == ["_"]
    raw["intro"] = "概要です。"
    first["tip"] = "`x` と `_()` を使います。"
    assert N.check_chapter(raw, [3, 8], known, final=True).unverified == ["x", "_"]


def test_下線を使う解説は頼み直さず保存して再利用する(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    def read(path: str) -> str:
        return _read(path).replace("svc = OrderService(db)", "svc, _ = OrderService(db), None")

    original = chapter_answer

    def answer(task: dict[str, Any], bad: bool) -> dict[str, Any]:
        result = original(task, bad)
        if task.get("chapter") == "POST /orders":
            result["steps"][0]["what"] = "使わない値を `_` に入れます。"
        return result

    monkeypatch.setattr(__name__ + ".chapter_answer", answer)
    store = MemoryInsightStore()
    model = FakeNarrator()
    _narrate(code_map, model, store, read)
    assert sum(r["task"].get("chapter") == "POST /orders" for r in model.runs) == 1
    again = FakeNarrator()
    _narrate(code_map, again, store, read)
    assert not again.runs


def test_共有関数は最初の章の初出だけを分割境界で一度頼む(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(uc, "MAX_ASKED", 2)
    steps = [
        Step(i, name, "function", 0, None, 0, "f.py", 1, 1, status)
        for i, (name, status) in enumerate(
            [("a", "explain"), ("s", "shared"), ("s", "shared"), ("b", "explain")], 1
        )
    ]
    first = Chapter("x", 1, "feature", "先頭", entry="a", steps=steps)
    later = replace(first, id="y", title="次の章")
    c = Course(3, 3, 3, [], [], [first, later])
    packs = uc.chapter_parts(first, None, None, course_=c)
    assert [p["asked"] for p in packs] == [[1, 2], [4]]
    assert [p["kind"] for p in packs] == ["chapter", "chapter_more"]
    assert packs[1]["part"] == 2
    assert uc.chapter_pack(first, None, None, course_=c) == packs[0]
    assert uc.chapter_pack(later, None, None, course_=c)["asked"] == [1, 4]


def test_共有の初出は空でも生成と集計で各一度調べ地図が変われば更新する() -> None:
    entries = ["app.a", "app.b"]
    m = CodeMap(
        nodes=[Node("app", NodeKind.MODULE, "app", "app.py")]
        + [
            Node(n, NodeKind.FUNCTION, n.split(".")[-1], "app.py", i, i, "app")
            for i, n in enumerate([*entries, "app.log"], 1)
        ],
        entry_points=[EntryPoint(n, "fastapi", "route", "GET", f"/{n}") for n in entries],
    )
    assert uc.shared_first(course(m)) == {}
    with patch.object(uc, "shared_first", wraps=uc.shared_first) as first:
        _narrate(m, FakeNarrator(), MemoryInsightStore(), None)
        assert first.call_count == 1
        first.reset_mock()
        before = uc._wanted(m, REPO, None, None)
        assert uc._wanted(m, REPO, None, None) == before
        assert first.call_count == 1

        m.edges.extend(Edge(n, "app.log", EdgeKind.CALLS, EdgeStatus.RESOLVED) for n in entries)
        after = uc._wanted(m, REPO, None, None)
        assert first.call_count == 2
        assert after[1][0][3] == (1, 2)
        assert after[2][0][3] == (1,)


@pytest.mark.parametrize("mode", ["missing", "empty", "blank", "partial"])
def test_大事なデータの不足分だけを頼み直す(code_map: CodeMap, mode: str) -> None:
    target = course(code_map).chapter("data").items[0].node_id

    class Missing(FakeNarrator):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
            result = await super().run(**kw)
            if task["kind"] == "book":
                if mode == "missing":
                    del result["data"]
                elif mode == "empty":
                    result["data"] = []
                elif mode == "blank":
                    result["data"][0]["fields"] = "　 "
                else:
                    result["data"][0]["class"] = task["classes"][1]["id"]
            return result

    store = MemoryInsightStore()
    model = Missing()
    stats = _narrate(code_map, model, store, read=None)
    books = [r for r in model.runs if r["task"]["kind"].startswith("book")]
    assert [r["task"]["kind"] for r in books] == ["book", "book_data"]
    assert stats["retried"] == 1
    assert books[1]["schema"]["required"] == ["data"]
    assert [c["id"] for c in books[1]["task"]["classes"]] == [target]
    assert "source" not in books[1]["task"]["classes"][0]
    saved = store.latest("book", uc._key(REPO, "book"))
    assert saved and saved["product"] == book_answer(books[0]["task"])["product"]
    assert target in {r["class"] for r in saved["data"]}
    assert len(saved["data"]) == (2 if mode == "partial" else 1)
    store.set_consent(REPO, False)
    view = uc.attach(
        {}, course(code_map).chapter("data"), store, repo=REPO, read=_read, code_map=code_map
    )
    assert [row["class"] for row in view["ai"]["data"]] == [target]
    again = FakeNarrator()
    _narrate(code_map, again, store, read=None)
    assert not again.runs


def test_空のままなら未完了で次回はデータだけを補う(code_map: CodeMap) -> None:
    class Empty(FakeNarrator):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
            if task["kind"] == "book_data":
                self.runs.append({"task": task})
                return {"data": []}
            result = await super().run(**kw)
            if task["kind"] == "book":
                result["data"] = []
            return result

    store = MemoryInsightStore()
    model = Empty()
    _narrate(code_map, model, store)
    assert len([r for r in model.runs if r["task"]["kind"].startswith("book")]) == 2

    def count() -> dict[str, int]:
        return uc.written(code_map, store, repo=REPO, read=_read, scopes=TreeSitterScopeReader())

    assert count()["done"] == count()["total"] - 1
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert [r["task"]["kind"] for r in again.runs] == ["book_data"]
    assert count()["done"] == count()["total"]


def test_補完時の通信エラーを伝え本文と完了した章は残す(code_map: CodeMap) -> None:
    class Interrupted(FakeNarrator):
        async def run(self, **kw: Any) -> dict[str, Any]:
            result = await super().run(**kw)
            if "product" in result:
                result["data"] = []
            elif "data" in result:
                raise LlmFailed("補完中に切断")
            return result

    store = MemoryInsightStore()
    with pytest.raises(LlmFailed, match="補完中に切断"):
        _narrate(code_map, Interrupted(), store)
    saved = store.latest("book", uc._key(REPO, "book"))
    assert saved and saved["product"] and not saved["data"]
    model = FakeNarrator()
    _narrate(code_map, model, store)
    assert [r["task"]["kind"] for r in model.runs] == ["book_data"]


def test_データ対象なしなら空でも再送せず完了(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text(
        "def run():\n    pass\nif __name__ == '__main__':\n    run()\n"
    )
    graph = index(tmp_path)
    store = MemoryInsightStore()
    model = FakeNarrator()
    assert _narrate(graph, model, store, None)["retried"] == 0
    assert (
        next(r["task"] for r in model.runs if r["task"]["kind"] == "book")["required_classes"] == []
    )
    saved = store.latest("book", uc._key(REPO, "book"))
    assert saved and saved["data"] == []
    again = FakeNarrator()
    _narrate(graph, again, store, None)
    assert again.runs == []


@pytest.mark.parametrize("fail_first", [False, True])
def test_初回と全体再試行で章の必須クラスだけを明示する(
    code_map: CodeMap, fail_first: bool
) -> None:
    class BookModel(FakeNarrator):
        retry = fail_first

        async def run(self, **kw: Any) -> dict[str, Any]:
            result = await super().run(**kw)
            if "product" in result and self.retry:
                self.retry = False
                del result["product"]
            return result

    model = BookModel()
    store = MemoryInsightStore()
    stats = _narrate(code_map, model, store, read=None)
    books = [r for r in model.runs if r["task"]["kind"].startswith("book")]
    assert len(books) == 1 + int(fail_first)
    assert stats["retried"] == int(fail_first)
    for request in books:
        task = request["task"]
        assert task["kind"] == "book"
        assert task["required_classes"] == ["sample_app.db.Session"]
        assert "sample_app.services.orders.OrderService" in {x["id"] for x in task["classes"]}
        assert not uc._sources(task)
        rules = request["prompt"].split(uc.TASK_MARK)[0]
        for term in (
            "required_classes",
            "必須",
            "任意",
            "class",
            "represents",
            "fields",
            "lifecycle",
            "空白",
        ):
            assert term in rules
    again = FakeNarrator()
    _narrate(code_map, again, store, read=None)
    assert not again.runs


def test_本全体を頼み直してもデータが空なら上限を守り次回は不足分だけ(code_map: CodeMap) -> None:
    class Empty(FakeNarrator):
        first = True

        async def run(self, **kw: Any) -> dict[str, Any]:
            result = await super().run(**kw)
            if "product" in result:
                if self.first:
                    self.first = False
                    del result["product"]
                result["data"] = []
            return result

    store = MemoryInsightStore()
    model = Empty()
    stats = _narrate(code_map, model, store)
    books = [r["task"] for r in model.runs if r["task"]["kind"].startswith("book")]
    assert stats["retried"] == 1
    assert [task["kind"] for task in books] == ["book", "book"]
    assert books[0]["required_classes"] == books[1]["required_classes"] == ["sample_app.db.Session"]
    again = FakeNarrator()
    _narrate(code_map, again, store)
    assert [r["task"]["kind"] for r in again.runs] == ["book_data"]
    assert [x["id"] for x in again.runs[0]["task"]["classes"]] == books[0]["required_classes"]
    assert N.data_rows(store.latest("book", uc._key(REPO, "book")) or {}).keys() == set(
        books[0]["required_classes"]
    )


def test_前半は対象変更後に古い解説を表示せず新しい対象を生成し再利用する(tmp_path: Path) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, False)

    def build(target: str) -> CodeMap:
        (tmp_path / "app.py").write_text(f"class A: pass\nclass B: pass\ndef run(): {target}()\n")
        m = index(tmp_path)
        m.entry_points = [EntryPoint("app.run", "fastapi", "route", "GET", "/")]
        return m

    def shown(m: CodeMap) -> list[str]:
        view = uc.attach({}, course(m).chapter("data"), store, repo=REPO, read=_read, code_map=m)
        return [row["class"] for row in view["ai"]["data"]]

    old = build("A")
    _narrate(old, FakeNarrator(), store, None)
    assert shown(old) == ["app.A"]
    new = build("B")
    assert shown(new) == []
    model = FakeNarrator()
    _narrate(new, model, store, None)
    assert [r["task"]["required_classes"] for r in model.runs if r["task"]["kind"] == "book"] == [
        ["app.B"]
    ]
    assert shown(new) == ["app.B"]
    again = FakeNarrator()
    _narrate(new, again, store, None)
    assert not again.runs


def test_共通認可を各章に残し公開の誤答を防ぐ(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text(
        "from fastapi import APIRouter\nr = APIRouter()\n"
        + "".join(
            f'@r.post("/{i}", name="edit{i}")\ndef change{i}(): return {i}\n' for i in range(8)
        )
    )
    (tmp_path / "main.py").write_text("""from fastapi import FastAPI, Depends
from api import r
from policy import check
app = FastAPI()
checks = [Depends(check)]
app.include_router(r, dependencies=checks)
""")
    policy = tmp_path / "policy.py"
    policy.write_text("""from fastapi import Depends
def verify(request):
    route = request.scope["route"]
    if route.name in {"health"}: return
    if route.name.startswith("edit"):
        enforce({"POST": "manage_items", "GET": "other_method"}[request.method])
def check(user=Depends(verify)): pass
""")

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    graph = index(tmp_path)
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeNarrator()
    _narrate(graph, model, store, read)
    chapters = [ch for ch in course(graph).chapters if (ch.entry or "").startswith("api.change")]
    assert len(chapters) == 8
    for ch in chapters:
        run = next(r for r in chapter_runs(model) if r["task"]["entry"] == ch.entry)
        assert "policy.check" in run["task"]["guards"]
        assert "manage_items" in run["prompt"]
        view = {"steps": [{"order": s.order, "status": s.status} for s in ch.steps]}
        out = uc.attach(
            view, ch, store, repo=REPO, read=read, scopes=TreeSitterScopeReader(), code_map=graph
        )
        access = out["ai"]["access"]
        assert "ログインしていなくても" not in access
        assert "policy.verify" in access and "manage_items" in access
        assert "other_method" not in access
        assert "edit" + str(ch.entry)[-1] in access
    model = FakeNarrator()
    _narrate(graph, model, store, read)
    assert not model.runs
    policy.write_text(policy.read_text().replace("manage_items", "other_role"))
    _narrate(index(tmp_path), model, store, read)
    assert sum(r["task"]["entry"].startswith("api.change") for r in chapter_runs(model)) == 8
    model = FakeNarrator()
    _narrate(graph, model, MemoryInsightStore(), None)
    for value in ("manage_items", "other_role", "other_method", "startswith(", "if route.name"):
        assert value not in str(model.runs)


def test_公開例外と管理対象を照合し誤った公開文だけ除く(tmp_path: Path) -> None:
    from tansaku.application.usecases import route_access

    (tmp_path / "service.py").write_text("""from fastapi import FastAPI, Depends
OPEN = {"ping"}
MANAGED: set[str] = {"update"}
RULES = {"GET": "view", "PUT": "write"}
def guard(request):
    route = request.scope["route"]
    if route.name in OPEN:
        return
    if route.name in MANAGED:
        check(RULES.get(request.method))
app = FastAPI(dependencies=[Depends(guard)])
@app.put("/")
def update(): pass
@app.get("/")
def ping(): pass
""")
    graph = index(tmp_path)

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    change = route_access.evidence(graph, "service.update", read)
    ping = route_access.evidence(graph, "service.ping", read)
    assert change and ping
    assert "OPEN`（記載値に照らすと非該当" in change
    assert "MANAGED`（記載値に照らすと該当" in change
    assert "write" in change and "view" not in change
    assert "OPEN`（記載値に照らすと該当" in ping and "未確認" in ping
    assert "MANAGED`（記載値に照らすと非該当" in ping
    assert "write" not in ping
    limited = route_access.evidence(graph, "service.update", None)
    assert limited and "未確認" in limited and "MANAGED" not in limited and "write" not in limited
    payload = {
        "intro": "誰でも利用できます。結果を返します。",
        "access": "認証不要です。",
        "steps": [{"what": "ログインなしで使えます。"}],
    }
    route_access.apply({"access_evidence": limited}, payload)
    assert payload == {
        "intro": "結果を返します。",
        "access": limited,
        "steps": [{"what": route_access.UNKNOWN}],
    }


def test_利用者名をルート名と取り違えない(tmp_path: Path) -> None:
    from tansaku.application.usecases import route_access

    (tmp_path / "api.py").write_text("""from fastapi import FastAPI, Depends
def guard(request, user):
    if user.name in {"edit"}: return
    route_name = request.scope["route"].name
    if route_name in {"edit"}:
        if request.method == "PUT":
            require("change")
app = FastAPI(dependencies=[Depends(guard)])
@app.put("/")
def edit(): pass
""")
    text = route_access.evidence(
        index(tmp_path), "api.edit", lambda path: (tmp_path / path).read_text()
    )
    assert text and "user.name" not in text and "route_name" in text and "change" in text


SHARED_AUTH = SAMPLE.parent / "shared_auth"


def test_ループ登録の各章で別ファイルの必要範囲を示す() -> None:
    graph = index(SHARED_AUTH)
    expected = {
        "catalog.browse": ("GET /v2/records", "read"),
        "catalog.modify": ("PATCH /v2/records", "operate"),
        "catalog.history": ("GET /v2/audit", "admin"),
        "session.begin": ("POST /v2/start", "公開例外"),
    }

    def read(path: str) -> str:
        return (SHARED_AUTH / path).read_text()

    original = chapter_answer

    def wrong(task: dict[str, Any], bad: bool) -> dict[str, Any]:
        answer = original(task, bad)
        answer.update(
            access="ログインを求めません。",
            intro="一覧です。ログインや管理者権限を確認しません。",
            flow="ログインを求めません。結果を返します。",
            pitfalls=["ログインや管理者権限を確認しません。"],
        )
        return answer

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeNarrator()
    with patch(f"{__name__}.chapter_answer", wrong):
        _narrate(graph, model, store, read)
    chapters = {ch.entry: ch for ch in course(graph).chapters if ch.entry in expected}
    assert set(chapters) == set(expected)
    for entry, (path, scope) in expected.items():
        ch = chapters[entry]
        task = next(r["task"] for r in chapter_runs(model) if r["task"]["entry"] == entry)
        assert "deps.authorize" in task["guards"]
        access = task["access_evidence"]
        assert path in access and "security.required_scope" in access
        assert "APIRoute の場合" in access
        assert scope in access and "未確認" not in access
        assert all(other not in access for _, other in expected.values() if other != scope)
        view = {"steps": [{"order": s.order, "status": s.status} for s in ch.steps]}
        ai = uc.attach(
            view, ch, store, repo=REPO, read=read, scopes=TreeSitterScopeReader(), code_map=graph
        )["ai"]
        assert ai["access"] == access
        assert "未確認" not in str(ai) and "確認しません" not in str(ai)
        assert ai["intro"] == "一覧です。" and ai["flow"] == "結果を返します。"
    model = FakeNarrator()
    _narrate(graph, model, MemoryInsightStore(), None)
    for run in chapter_runs(model):
        if run["task"]["entry"] in expected:
            assert "未確認" in run["task"]["access_evidence"]
            assert all(
                token not in run["prompt"]
                for token in ("PUBLIC_OPERATIONS", "ADMIN_OPERATIONS", "SAFE_METHODS", "operate")
            )


def test_別ファイルの判定が動的か検査が無ければ推測しない(tmp_path: Path) -> None:

    copytree(SHARED_AUTH, tmp_path, dirs_exist_ok=True)

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    security = read("security.py")
    for changed in [
        security.replace('frozenset({"begin"})', "lookup()"),
        security.replace('frozenset({"GET", "HEAD"})', "methods()"),
    ]:
        (tmp_path / "security.py").write_text(changed)
        text = evidence(index(tmp_path), "catalog.browse", read)
        assert text and "未確認" in text and "`read`" not in text
    (tmp_path / "security.py").write_text(security)
    (tmp_path / "deps.py").write_text(
        read("deps.py").replace("principal.allows(scope)", "principal.active")
    )
    text = evidence(index(tmp_path), "catalog.history", read)
    assert text and "未確認" in text and "admin" not in text


def test_共通認可の別名と判定先の変更を追う(tmp_path: Path) -> None:

    copytree(SHARED_AUTH, tmp_path, dirs_exist_ok=True)

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    (tmp_path / "app.py").write_text(
        read("app.py").split("for router")[0]
        + "app.include_router(catalog.router,dependencies=authorized)"
    )
    (tmp_path / "deps.py").write_text(
        read("deps.py")
        .replace("import required_scope", "import required_scope as choose")
        .replace(
            'required_scope(route) if isinstance(route, APIRoute) else "read"', "choose(route)"
        )
        .replace("not principal.allows", "principal is None or not principal.permits")
    )
    graph = index(tmp_path)
    for value in ("admin", "maintain"):
        (tmp_path / "security.py").write_text(read("security.py").replace('"admin"', f'"{value}"'))
        text = evidence(graph, "catalog.history", read)
        assert text and value in text and "未確認" not in text


def test_認可と矛盾するログインの否定を残さない() -> None:
    from tansaku.application.usecases import route_access

    payload = {"flow": "ログインを求めません。結果を返します。ログインや管理者権限を確認しません。"}
    route_access.apply({"access_evidence": "必要な範囲は admin です。"}, payload)
    assert payload["flow"] == "結果を返します。"


def test_同じ登録の複数メソッドを集合で判定し別の登録には広げない(tmp_path: Path) -> None:

    copytree(SHARED_AUTH, tmp_path, dirs_exist_ok=True)

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    (tmp_path / "app.py").write_text(
        read("app.py") + '\napp.include_router(catalog.router,prefix="/other")'
    )
    (tmp_path / "catalog.py").write_text(
        read("catalog.py").replace(
            '@router.get("/records")', '@router.api_route("/records",methods=["GET","PATCH"])'
        )
    )
    text = evidence(index(tmp_path), "catalog.browse", read)
    assert text and text.count("`operate`") == 2 and "`read`" not in text
    assert "GET /other/records の依存は未確認" in text
    assert "PATCH /other/records の依存は未確認" in text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("isinstance(route, APIRoute)", "enabled()"),
        ("isinstance(route, APIRoute)", "isinstance(principal, APIRoute)"),
        ("from fastapi.routing", "from unrelated"),
        (
            "    scope = required_scope(route)",
            '    other = request.scope.get("route")\n    scope = required_scope(other)',
        ),
        (
            "    scope = required_scope(route)",
            "    try: pass\n    except Exception as APIRoute: pass\n    scope = required_scope(route)",
        ),
        ("from security", "class APIRoute: pass\nfrom security"),
        ("request: Request", "request: Request, APIRoute"),
        ("    principal = request.user", "    isinstance = custom\n    principal = request.user"),
        ("    request.state.principal", "    scope = dynamic()\n    request.state.principal"),
    ],
)
def test_条件や型の参照が不確かなときは必要範囲を選ばない(
    tmp_path: Path, old: str, new: str
) -> None:
    copytree(SHARED_AUTH, tmp_path, dirs_exist_ok=True)
    deps = tmp_path / "deps.py"
    assert old in deps.read_text()
    deps.write_text(deps.read_text().replace(old, new))
    text = evidence(index(tmp_path), "catalog.history", lambda p: (tmp_path / p).read_text())
    assert text and "未確認" in text and "`admin`" not in text and "`read`" not in text


def test_以前の章に異なる形式や指示の続きを混ぜない() -> None:
    head = {"previous": True, "scoped": True}
    assert uc._same_edition(head, head)
    assert not uc._same_edition(head, {"previous": True})
    assert not uc._same_edition(head, {**head, "settings": "別の指示"})
    assert not uc._same_edition({"scoped": True}, head)

"""設計読み役（Architect）の流れ（ADR 0044）。何をどの順で頼むかはプログラムが決める。偽物の LLM で確かめる。"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.adapters.store.memory import MemoryInsightStore
from tansaku.application.ports import LlmFailed, ToolSpec
from tansaku.application.usecases import architecture, incremental, source_tool
from tansaku.application.usecases import credentials as cred
from tansaku.application.usecases import insight as uc
from tansaku.domain import insight
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"
REPO = "/repo"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def _read(rel: str) -> str:
    return (SAMPLE / rel).read_text()


class FakeArchitect:
    """頼まれたモジュールに決まった解説を返す偽物。渡されたものを覚える。"""

    def __init__(self, broken: set[str] | None = None, fail: bool = False) -> None:
        self.runs: list[dict[str, Any]] = []
        self.broken = broken or set()  # 1 回目は地図に無い名前を書くモジュール
        self.fail = fail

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
        self.runs.append(
            {"system": system, "prompt": prompt, "tools": tools, "env": env, "schema": schema}
        )
        if self.fail:
            raise LlmFailed("LLM が答えを返せませんでした（error_max_turns）")
        task = json.loads(prompt.split(uc.TASK_MARK, 1)[1])
        if task["kind"] == "chapter":
            return {
                "intro": "注文を受け付ける機能です。",
                "access": "誰でも使えます。",
                "prerequisites": [],
                "steps": [
                    {
                        "step": n,
                        "summary": "この関数の要点です。",
                        "what": "この関数の働きです。",
                        "why": "",
                        "tip": "",
                    }
                    for n in task["asked"]
                ],
                "flow": "入力が保存され、結果が返ります。",
                "pitfalls": [],
                "questions": [],
            }
        if task["kind"] == "book":
            return {
                "product": {
                    "purpose": "注文を扱う API です。",
                    "problem": "手作業を減らします。",
                    "users": "店が使います。",
                },
                "use_cases": [
                    {
                        "title": "注文する",
                        "story": "品物を注文します。",
                        "entry": task["entries"][0]["id"],
                    }
                ],
                "glossary": [],
                "stack": [],
                "design": {
                    "idea": "層に分けています。",
                    "journey": "入口から保存へ進みます。",
                    "where_to_add": "入口に足します。",
                    "cautions": [],
                },
                "data": [
                    {
                        "class": c["id"],
                        "represents": "注文です。",
                        "fields": "品目です。",
                        "lifecycle": "入口で作ります。",
                    }
                    for c in task["classes"][:7]
                ],
            }
        if task["kind"] == "modules":
            out = []
            for m in task["modules"]:
                bad = m["id"] in self.broken
                if bad:
                    self.broken.discard(m["id"])
                out.append(
                    {
                        "module": m["id"],
                        "role": f"{m['id'].split('.')[-1]} の役目を受け持つ",
                        "detail": "`ghost_fn` を呼びます。"
                        if bad
                        else "この部分の仕事をまとめます。",
                        "layer": None,
                        "key_defs": [d["id"] for d in m["defs"][:2]],
                    }
                )
            return {"modules": out}
        return {
            "overview": {
                "purpose": "品物と注文を扱う小さな Web API です。",
                "how_to_read": "受け口から処理へ順にたどります。",
                "start_at": [task["entries"][0]["id"]] if task["entries"] else [],
            },
            "features": [
                {"feature": f["id"], "name": f"{f['name']}の機能", "summary": "まとめた入口です。"}
                for f in task["features"]
            ],
        }


def _creds() -> MemoryCredentialStore:
    s = MemoryCredentialStore()
    cred.save(s, "api_key", KEY)
    return s


def _build(
    code_map: CodeMap, model: FakeArchitect, store: MemoryInsightStore, **kw: Any
) -> dict[str, Any]:
    return asyncio.run(
        uc.build(code_map, model, store, _creds(), repo=REPO, read=kw.pop("read", _read), **kw)
    )


def test_読む順はプログラムが決め_毎回同じ(code_map: CodeMap) -> None:
    a, omitted = uc.plan(code_map)
    b, _ = uc.plan(code_map)
    assert a == b
    assert omitted == 0
    assert all(not m.startswith("tests") for m in a)
    small, omitted = uc.plan(code_map, max_modules=2)
    assert small == a[:2]
    assert omitted == len(a) - 2


def test_許可が無ければ始めない(code_map: CodeMap) -> None:
    with pytest.raises(uc.ConsentRequired):
        _build(code_map, FakeArchitect(), MemoryInsightStore())


def test_認証が無ければ始めない(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    with pytest.raises(cred.NoCredential):
        asyncio.run(
            uc.build(
                code_map, FakeArchitect(), store, MemoryCredentialStore(), repo=REPO, read=_read
            )
        )


def test_許可があればソースを渡し_無ければ地図だけを渡す(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeArchitect()
    view = _build(code_map, model, store)
    assert view["source_sent"] is True
    first = model.runs[0]
    assert "def " in first["prompt"]  # ソースの行が入る
    assert "read_source" in {t.name for t in first["tools"]}

    store2 = MemoryInsightStore()
    store2.set_consent(REPO, False)
    model2 = FakeArchitect()

    def forbidden(path: str) -> str:
        pytest.fail(f"送信不許可のまま読み込んだ: {path}")

    view2 = _build(code_map, model2, store2, read=forbidden)
    for run in model2.runs:
        assert "readme" not in json.loads(run["prompt"].split(uc.TASK_MARK, 1)[1])
    assert view2["source_sent"] is False
    assert "def " not in model2.runs[0]["prompt"]
    assert "read_source" not in {t.name for t in model2.runs[0]["tools"]}


def test_形を決めて頼み_道具は読むものだけ(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeArchitect()
    _build(code_map, model, store)
    run = model.runs[0]
    assert run["schema"]["required"] == ["modules"]
    assert {t.name for t in run["tools"]} <= {"read_source", "node", "callers", "find_nodes"}
    assert run["env"]["ANTHROPIC_API_KEY"] == KEY
    assert insight.PROMPT_VERSION in uc.system_prompt()


def test_全部のモジュールと全体像と機能の解説ができる(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    view = _build(code_map, FakeArchitect(), store)
    planned, _ = uc.plan(code_map)
    assert sorted(view["modules"]) == sorted(planned)
    assert all(m["origin"] == "llm" for m in view["modules"].values())
    assert view["overview"]["origin"] == "llm"
    feats = {f.id for f in architecture.features(code_map)}
    assert set(view["features"]) == feats
    assert view["progress"] == {"done": view["progress"]["total"], "total": len(planned) + 1}


def test_地図に無い名前を書いたモジュールだけ_誤りを添えて頼み直す(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    planned, _ = uc.plan(code_map)
    model = FakeArchitect(broken={planned[0]})
    view = _build(code_map, model, store)
    retry = [r for r in model.runs if "ghost_fn" in r["prompt"]]
    assert len(retry) == 1
    task = json.loads(retry[0]["prompt"].split(uc.TASK_MARK, 1)[1])
    assert [m["id"] for m in task["modules"]] == [planned[0]]
    assert view["modules"][planned[0]]["unverified"] == []


def test_同じ中身なら使い回し_LLM_を呼ばない(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _build(code_map, FakeArchitect(), store)
    again = FakeArchitect()
    view = _build(code_map, again, store)
    assert again.runs == []
    assert view["modules"]


def test_許可を変えたら作り直す(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _build(code_map, FakeArchitect(), store)
    store.set_consent(REPO, False)
    assert uc.view(code_map, store, repo=REPO, read=_read)["modules"] == {}
    model = FakeArchitect()
    _build(code_map, model, store)
    assert model.runs


def test_LLM_が落ちたら_そこまでの分は残る(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    with pytest.raises(LlmFailed):
        _build(code_map, FakeArchitect(fail=True), store)
    assert uc.view(code_map, store, repo=REPO, read=_read)["modules"] == {}


def test_read_source_は地図にあるファイルだけを_行の上限まで返す(code_map: CodeMap) -> None:
    budget = source_tool.ReadBudget(2)
    tool = source_tool.read_source_tool(code_map, _read, budget)
    got = tool.run({"file": "sample_app/main.py", "start": 1, "end": 5})
    assert got["lines"][0].startswith("1|")
    assert len(got["lines"]) <= 5
    assert "error" in tool.run({"file": "../secret.txt"})
    tool.run({"file": "sample_app/main.py"})
    assert "error" in tool.run({"file": "sample_app/main.py"})  # 回数の上限


def test_進み具合を知らせる(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    seen: list[tuple[int, int]] = []
    _build(code_map, FakeArchitect(), store, on_progress=lambda d, t: seen.append((d, t)))
    assert seen[-1][0] == seen[-1][1]
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)


def test_層の名前はアーキテクチャの層と同じ() -> None:
    ids = {ly[0] for ly in architecture.LAYERS} - {architecture.UNCLASSIFIED}
    assert set(insight.LAYER_IDS) == ids


def test_手順を順に記録し_最後はすべて済(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    seen: list[list[dict[str, Any]]] = []
    view = _build(code_map, FakeArchitect(), store, on_steps=seen.append)
    ids = [s["id"] for s in uc.step_list()]
    assert ids == ["consent", "plan", "modules", "verify", "overview", "chapters", "save"]
    assert [s["status"] for s in seen[-1]] == ["done"] * 7
    assert [s["status"] for s in view["steps"]] == ["done"] * 7
    # 途中で、解説の手順が実行中になり、そのとき前の手順は済、後ろは待ち
    mid = next(s for s in seen if s[2]["status"] == "running")
    assert [s["status"] for s in mid[:2]] == ["done", "done"]
    assert [s["status"] for s in mid[4:]] == ["waiting", "waiting", "waiting"]
    planned, _ = uc.plan(code_map)
    mods = seen[-1][2]
    assert mods["done"] == mods["total"] == len(planned)
    assert "頼み" in mods["note"]


def test_頼み直した数を照らす手順に出す(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    planned, _ = uc.plan(code_map)
    view = _build(code_map, FakeArchitect(broken={planned[0]}), store)
    verify = view["steps"][3]
    assert verify["id"] == "verify"
    assert "頼み直し 1 個" in verify["note"]


def test_使い回したときは_そう書く(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _build(code_map, FakeArchitect(), store)
    seen: list[list[dict[str, Any]]] = []
    _build(code_map, FakeArchitect(), store, on_steps=seen.append)
    assert "使い回し" in seen[-1][2]["note"]


def test_落ちたら_その手順を失敗にする(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    seen: list[list[dict[str, Any]]] = []
    with pytest.raises(LlmFailed):
        _build(code_map, FakeArchitect(fail=True), store, on_steps=seen.append)
    st = {s["id"]: s["status"] for s in seen[-1]}
    assert st["modules"] == "failed"
    assert st["overview"] == "waiting"


def test_作る前の_view_の手順はすべて待ち(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    view = uc.view(code_map, store, repo=REPO, read=_read)
    assert [s["status"] for s in view["steps"]] == ["waiting"] * 7


class StopsInChapters(FakeArchitect):
    """機能の章を 1 つ作ったところで落ちる偽物（サーバーが途中で止まったのと同じ）。"""

    def __init__(self) -> None:
        super().__init__()
        self.chapters = 0

    async def run(self, **kw: Any) -> dict[str, Any]:
        task = json.loads(kw["prompt"].split(uc.TASK_MARK, 1)[1])
        if task["kind"] == "chapter":
            self.chapters += 1
            if self.chapters == 2:
                raise LlmFailed("止まった")
        return await super().run(**kw)


def test_章が足りなければ_済ではなく途中まで(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    with pytest.raises(LlmFailed):
        _build(code_map, StopsInChapters(), store)
    view = uc.view(code_map, store, repo=REPO, read=_read)
    assert view["status"] == "partial"
    assert view["chapters"]["done"] < view["chapters"]["total"]
    # 落ちた 1 章のほかは、同時に頼んだ分も作り終えて残る
    assert view["chapters"]["done"] == view["chapters"]["total"] - 1
    # 前の仕事が「済」で終わったと覚えていても、章が足りなければ途中まで
    assert uc.view(code_map, store, repo=REPO, read=_read, status="done")["status"] == "partial"
    # 落ちたと覚えているときは、落ちたまま
    assert uc.view(code_map, store, repo=REPO, read=_read, status="failed")["status"] == "failed"
    _build(code_map, FakeArchitect(), store)
    view = uc.view(code_map, store, repo=REPO, read=_read)
    assert view["status"] == "done"
    assert view["chapters"]["done"] == view["chapters"]["total"]


def test_許可を決める前は_章の数を出さない(code_map: CodeMap) -> None:
    view = uc.view(code_map, MemoryInsightStore(), repo=REPO, read=_read)
    assert view["chapters"] is None


def test_章の内訳の説明は_使い回し・書き直し・初めてと理由を言う() -> None:
    """Issue #204。実装の言葉（指紋・キャッシュ）は出さない。"""
    note = uc.plan_note({"reused": 30, "rewrite": 12, "new": 4})
    assert note == (
        "前の説明をそのまま使う章 30・書き直す章 12（コードか、その見せ方が変わったため）・初めて書く章 4"
    )
    assert uc.plan_note({"reused": 46, "rewrite": 0, "new": 0}) == "前の説明をそのまま使う章 46"
    assert uc.plan_note({"reused": 0, "rewrite": 0, "new": 5}) == "初めて書く章 5"


def test_作り終えたときの文も_内訳と同じ言い方にする() -> None:
    """Issue #210。「0 か所を書きました」とは書かない。"""
    assert uc.done_note({"reused": 35, "rewrite": 0, "new": 0}) == "前の説明をそのまま使う章 35"
    assert (
        uc.done_note({"reused": 30, "rewrite": 4, "new": 1})
        == "前の説明をそのまま使う章 30・書き直した章 4・初めて書いた章 1"
    )


class SlowArchitect(FakeArchitect):
    """少し待ってから答える偽物。モジュールの解説を同時に頼まれた数の最大を覚える。"""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0
        self.most = 0

    async def run(self, **kw: Any) -> dict[str, Any]:
        modules = '"kind": "modules"' in kw["prompt"]
        if modules:
            self.now += 1
            self.most = max(self.most, self.now)
        await asyncio.sleep(0.01)
        try:
            return await super().run(**kw)
        finally:
            if modules:
                self.now -= 1


def test_モジュールの解説も_並べて頼み_全部そろえる(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Issue #265：初めて読み込むときに、6 個ずつ 1 回ずつ順に頼んでいたので遅かった
    monkeypatch.setattr(uc, "BATCH", 1)
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = SlowArchitect()
    seen: list[tuple[int, int]] = []
    _build(code_map, model, store, on_progress=lambda d, t: seen.append((d, t)))
    planned, _ = uc.plan(code_map)
    assert len(planned) > 2 and model.most > 1
    assert set(uc.view(code_map, store, repo=REPO, read=_read)["modules"]) == set(planned)
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)


def test_部分変更と全再生成と設定変更(code_map: CodeMap, monkeypatch: pytest.MonkeyPatch) -> None:
    from tansaku.application.usecases import architect_prompt

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    first = FakeArchitect()
    _build(code_map, first, store)

    def changed(path: str) -> str:
        return _read(path) + ("\n# changed" if path.endswith("/util.py") else "")

    delta = FakeArchitect()
    partial = _build(code_map, delta, store, read=changed)
    tasks = [json.loads(r["prompt"].split(uc.TASK_MARK)[1]) for r in delta.runs]
    sent = {m["id"] for t in tasks if t["kind"] == "modules" for m in t["modules"]}
    assert {"sample_app.util", "sample_app.services.items"} <= sent
    assert 0 < len(delta.runs) < len(first.runs)
    assert partial["generation"]["generated"] == len(delta.runs)
    assert partial["generation"]["reused"] == len(first.runs) - len(delta.runs)
    full = FakeArchitect()
    fresh = _build(code_map, full, store, read=changed, force=True)
    assert len(full.runs) == len(first.runs)
    assert fresh["generation"] == {"generated": len(full.runs), "reused": 0}
    for field in ("modules", "overview", "features", "chapters"):
        assert partial[field] == fresh[field]
    for change in ("model", "prompt", "consent"):
        if change == "prompt":
            monkeypatch.setattr(architect_prompt, "SYSTEM", "new")
        if change == "consent":
            store.set_consent(REPO, False)
        other = FakeArchitect()
        _build(code_map, other, store, read=changed, model_id="other")
        assert len(other.runs) == len(first.runs)


def test_全再生成失敗後も成功済みの分を再送しない(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _build(code_map, FakeArchitect(), store)
    with pytest.raises(LlmFailed):
        _build(code_map, StopsInChapters(), store, force=True)
    resumed = FakeArchitect()
    view = _build(code_map, resumed, store)
    assert view["status"] == "done"
    assert len(resumed.runs) == view["generation"]["generated"] == 1


def test_地図だけでも保存した指紋で本文変更を検知(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, False)
    files = {n.path: "one" for n in code_map.nodes}
    _build(code_map, FakeArchitect(), store, files=files)
    files["sample_app/util.py"] = "two"
    model = FakeArchitect()
    view = _build(code_map, model, store, files=files)
    assert view["generation"]["generated"] > 0
    assert view["generation"]["reused"] > 0
    assert all("def " not in r["prompt"] and "two" not in r["prompt"] for r in model.runs)


def test_参照先切替と削除と追加の道具(tmp_path: Path) -> None:
    class ExtraReader(FakeArchitect):
        async def run(self, **kw: Any) -> dict[str, Any]:
            task = json.loads(kw["prompt"].split(uc.TASK_MARK)[1])
            if task["kind"] == "modules" and task["modules"][0]["id"] == "observer":
                tool = next(t for t in kw["tools"] if t.name == "read_source")
                tool.run({"file": "left.py"})
            return await super().run(**kw)

    for name in ("left", "right", "observer", "other"):
        (tmp_path / f"{name}.py").write_text("def run():\n    return 1\n")
    main = tmp_path / "main.py"

    def select(target: str) -> None:
        main.write_text(
            f"""from fastapi import FastAPI
app = FastAPI()
from {target} import run
@app.get('/')
def start():
    return run()
"""
        )

    select("left")
    store = MemoryInsightStore()
    store.set_consent(REPO, True)

    def build() -> set[str]:
        model = ExtraReader()
        _build(index(tmp_path), model, store, read=lambda p: (tmp_path / p).read_text())
        tasks = [json.loads(r["prompt"].split(uc.TASK_MARK)[1]) for r in model.runs]
        return {m["id"] for t in tasks if t["kind"] == "modules" for m in t["modules"]}

    assert len(build()) == 5
    assert not build()
    select("right")
    assert build() == {"left", "right", "main", "observer"}
    (tmp_path / "right.py").unlink()
    assert build() == {"main", "observer"}
    assert not store.has("module", REPO + "\0right")


def test_全体像は生成直後に表示でき_README変更で無効になる(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    readme = "最初の説明"

    def read(path: str) -> str:
        return readme if path == "README.md" else _read(path)

    model = FakeArchitect()
    built = _build(code_map, model, store, read=read)
    shown = uc.view(code_map, store, repo=REPO, read=read)
    assert built["overview"] is not None
    assert shown["overview"] == built["overview"]
    assert shown["features"] == built["features"]
    tasks = [json.loads(run["prompt"].split(uc.TASK_MARK, 1)[1]) for run in model.runs]
    (task,) = [t for t in tasks if t["kind"] == "overview"]
    assert task["readme"] == readme
    inputs = incremental.inputs(code_map, store, REPO, "", read)
    assert store.get("overview", f"{REPO}\0repo", incremental.fingerprint(inputs.whole, task))

    readme = "書き直した説明"
    stale = uc.view(code_map, store, repo=REPO, read=read)
    assert stale["overview"] is None
    assert stale["features"] == {}
    assert stale["modules"] == built["modules"]
    again = FakeArchitect()
    rebuilt = _build(code_map, again, store, read=read)
    assert rebuilt["overview"] == built["overview"]
    assert [json.loads(r["prompt"].split(uc.TASK_MARK, 1)[1])["kind"] for r in again.runs] == [
        "overview",
        "book",
    ]


def test_全体像の指紋は送る材料と全体の指紋から作る(code_map: CodeMap) -> None:
    modules = {"b": {"role": "受付"}, "a": {"role": "保存"}}
    roles, task, digest = uc._overview_input(code_map, modules, lambda _: "説明", "whole")
    assert roles == {"b": "受付", "a": "保存"}
    assert task["modules"] == [{"id": "b", "role": "受付"}, {"id": "a", "role": "保存"}]
    assert task["readme"] == "説明"
    assert digest == incremental.fingerprint("whole", task)
    _, private, private_digest = uc._overview_input(code_map, modules, None, "whole")
    assert "readme" not in private
    assert private_digest != digest


@pytest.mark.parametrize(
    "claim",
    [
        "注文をデータベースに保存します。",
        "`OrderService` は空の注文を拒み、種類別の処理を呼んで保存します。",
        "`OrderService` の place が、注文を確かめてから種類ごとの処理を呼び、最後に保存します。",
        "`Session.save` が注文を保存する。",
        "`_ship_normal` が商品を配送します。",
        "`retry` が失敗時に再試行する。",
    ],
)
def test_実装と食い違うモジュールだけ頼み直す(code_map: CodeMap, claim: str) -> None:
    target = "sample_app.services.orders"

    class Mistaken(FakeArchitect):
        async def run(self, **kwargs: Any) -> dict[str, Any]:
            result = await super().run(**kwargs)
            for m in result.get("modules", []):
                if m["module"] == target:
                    m["detail"] = claim if "前の答え" not in kwargs["prompt"] else "保存しません。"
            return result

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = Mistaken()
    view = _build(code_map, model, store)
    assert view["modules"][target]["detail"] == "保存しません。"
    retries = [r["prompt"] for r in model.runs if "前の答え" in r["prompt"]]
    assert len(retries) == 1
    assert [m["id"] for m in json.loads(retries[0].split(uc.TASK_MARK)[1])["modules"]] == [target]


def test_未解決の呼び先候補の変更も照合する(code_map: CodeMap) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    _build(code_map, FakeArchitect(), store)

    def changed(path: str) -> str:
        if path == "sample_app/db.py":
            return _read(path).replace("return x", "self.rows.append(x)")
        return _read(path)

    model = FakeArchitect()
    _build(code_map, model, store, read=changed)
    tasks = [json.loads(r["prompt"].split(uc.TASK_MARK)[1]) for r in model.runs]
    asked = {m["id"] for task in tasks if task["kind"] == "modules" for m in task["modules"]}
    assert "sample_app.services.orders" in asked
    assert "sample_app.services.items" not in asked


def test_再試行後も誤りが残っても正しい文と役目を残す(code_map: CodeMap) -> None:
    target = "sample_app.services.orders"

    class Persistent(FakeArchitect):
        async def run(self, **kwargs: Any) -> dict[str, Any]:
            result = await super().run(**kwargs)
            for m in result.get("modules", []):
                if m["module"] == target:
                    m["detail"] = "空の注文を拒みます。`Session.save` が注文を保存します。"
            return result

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    module = _build(code_map, Persistent(), store)["modules"][target]
    assert module["role"] == "orders の役目を受け持つ"
    assert module["detail"] == "空の注文を拒みます。"


def test_章と概要の保存の矛盾だけ直し別機能と正常な文を保つ(code_map: CodeMap) -> None:
    orders = "fastapi:sample_app.main"
    other = "fastapi:sample_app.routers.items"

    class Inconsistent(FakeArchitect):
        async def run(self, **kwargs: Any) -> dict[str, Any]:
            result = await super().run(**kwargs)
            if "overview" in result:
                result["overview"]["purpose"] = (
                    "注文を検査します。`OrderService` は注文を保存します。"
                )
                for f in result["features"]:
                    if f["feature"] == orders:
                        f["summary"] = "注文を保存します。種類ごとに処理します。"
                    elif f["feature"] == other:
                        f["summary"] = "検索履歴を保存します。"
            if "intro" in result:
                result["intro"] = "`Session.save` は引数を返すだけで保存しません。"
                result["flow"] = "注文を検査します。`Session.save` が保存します。"
            return result

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = Inconsistent()
    view = _build(code_map, model, store)
    assert view["features"][orders]["summary"] == "種類ごとに処理します。"
    assert view["features"][other]["summary"] == "検索履歴を保存します。"
    assert view["overview"]["purpose"] == "注文を検査します。"
    chapter = store.latest("chapter", uc._key(REPO, "chapter:sample_app.main.create_order"))
    assert chapter and chapter["flow"] == "注文を検査します。"
    assert chapter["intro"] == "`Session.save` は引数を返すだけで保存しません。"
    model.runs.clear()
    assert _build(code_map, model, store)["features"] == view["features"]
    assert not model.runs


@pytest.mark.parametrize(
    ("summary", "expected"),
    [
        (
            "注文を受け付け、検査と種類ごとの処理をしてから保存します。アプリが動いているかを確かめる窓口もあります。",
            "注文を受け付け、検査と種類ごとの処理をします。アプリが動いているかを確かめる窓口もあります。",
        ),
        (
            "ウェブ経由で稼働確認に応答し、注文を受け付けます。注文データが空でないかを確かめ、種類に応じて処理を切り替えます。",
            "ウェブ経由で稼働確認に応答し、注文を受け付けます。注文データが空でないかを確かめ、種類に応じて処理を切り替えます。",
        ),
    ],
)
def test_機能要約の誤った保存だけを除き主機能を残す(
    code_map: CodeMap, summary: str, expected: str
) -> None:
    target = "fastapi:sample_app.main"
    name = "注文の受け付けと稼働確認機能"

    class Measured(FakeArchitect):
        async def run(self, **kwargs: Any) -> dict[str, Any]:
            result = await super().run(**kwargs)
            for feature in result.get("features", []):
                if feature["feature"] == target:
                    feature.update(name=name, summary=summary)
                else:
                    feature["summary"] = "内容を確認してから保存します。"
            return result

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = Measured()
    features = _build(code_map, model, store)["features"]
    assert features[target]["name"] == name
    assert features[target]["summary"] == expected
    assert (
        features["fastapi:sample_app.routers.items"]["summary"] == "内容を確認してから保存します。"
    )
    assert (
        sum(
            json.loads(r["prompt"].split(uc.TASK_MARK)[1])["kind"] == "overview" for r in model.runs
        )
        == 1
    )


def test_共通依存の本文変更では無関係な章を再利用する(tmp_path: Path) -> None:
    (tmp_path / "routes.py").write_text("""from fastapi import APIRouter
api = APIRouter()
@api.get("/")
def items(): return []
""")
    (tmp_path / "main.py").write_text("""from fastapi import FastAPI, Depends
from routes import api
from rules import allowed
app = FastAPI()
app.include_router(api, dependencies=[Depends(allowed)])
""")
    (tmp_path / "other.py").write_text("""from fastapi import FastAPI
app = FastAPI()
@app.get("/other")
def other(): return []
""")
    rules = tmp_path / "rules.py"
    rules.write_text('def allowed(req): return check(req, "read")')

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    store = MemoryInsightStore()
    store.set_consent(REPO, True)

    def requested() -> set[str]:
        fake = FakeArchitect()
        _build(index(tmp_path), fake, store, read=read)
        tasks = [json.loads(r["prompt"].split(uc.TASK_MARK)[1]) for r in fake.runs]
        return {t["entry"] for t in tasks if t["kind"] == "chapter"}

    assert {"routes.items", "other.other"} <= requested()
    assert not requested()
    rules.write_text('def allowed(req): return check(req, "write")')
    assert requested() == {"routes.items"}


def test_指示文だけ変わった解説は閲覧専用(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tansaku.application.usecases import narrator_prompt

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    model = FakeArchitect()
    original = _build(code_map, model, store)
    monkeypatch.setattr(narrator_prompt, "SYSTEM", "新しい指示")
    shown = uc.view(code_map, store, repo=REPO, read=_read)
    assert shown["overview"]["previous"]
    assert all(m["previous"] for m in shown["modules"].values())
    assert shown["progress"]["done"] == shown["chapters"]["done"] == 0
    assert shown["status"] == "idle"
    assert uc.view(code_map, store, repo=REPO, read=lambda p: _read(p) + "#")["overview"] is None
    store.set_consent(REPO, False)
    assert not uc.view(code_map, store, repo=REPO, read=_read)["modules"]
    store.set_consent(REPO, True)
    rebuilt = _build(code_map, FakeArchitect(), store)
    assert rebuilt["generation"] == original["generation"]
    assert rebuilt["overview"] == original["overview"]


def test_旧版は選択範囲と対象の鍵をまたがない(
    code_map: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tansaku.application.usecases import narrator_prompt, script_selection

    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    partial = script_selection.SelectedStore(store, True)
    asyncio.run(uc.build(code_map, FakeArchitect(), partial, _creds(), repo=REPO, read=_read))
    monkeypatch.setattr(narrator_prompt, "SYSTEM", "次の版")
    assert uc.view(code_map, store, repo=REPO, read=_read)["modules"] == {}
    shown = uc.view(code_map, partial, repo=REPO, read=_read)
    assert shown["overview"]["previous"]
    first, second, *_ = shown["modules"]
    other = store.latest("selected:module", f"{REPO}\0{second}")
    assert other
    store.put("selected:module", f"{REPO}\0{first}", "unrelated", other)
    assert first not in uc.view(code_map, partial, repo=REPO, read=_read)["modules"]


def test_ファイル指紋がない旧地図は同意した本文でだけ以前の役目を照合する(
    code_map: CodeMap,
) -> None:
    store = MemoryInsightStore()
    store.set_consent(REPO, True)
    old = incremental.inputs(code_map, store, REPO, "model", _read, pre_access=True)
    module = uc.plan(code_map, uc.MAX_MODULES)[0][0]
    store.put(
        "module",
        REPO + "\0" + module,
        old.module(module),
        {"insight": {"module": module, "role": "旧版"}},
    )
    shown = uc.view(code_map, store, repo=REPO, model_id="model", read=_read, legacy_full_map=True)
    assert shown["modules"][module]["previous"]
    assert shown["progress"]["done"] == 0
    assert not uc.view(
        code_map, store, repo=REPO, model_id="other", read=_read, legacy_full_map=True
    )["modules"]

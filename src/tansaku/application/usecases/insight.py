"""設計読み役（Architect）を裏で動かし、ガイドの解説を作る（ADR 0044）。

流れはプログラムが決める：
1. 読むモジュールを決まった順に選ぶ（plan）。大きいリポジトリは上限で切り、切った数を出す
2. モジュールごとの材料（地図の札・許可があればソースの頭）を決まった形で作る（module_pack）
3. BATCH 個ずつ LLM に頼み、答えの形を JSON Schema で固定する
4. 答えを地図と照らす（domain.insight）。外れたモジュールだけ、問題を添えて 1 回頼み直す
5. 全体像と機能の名前を、モジュールの役目を材料にして頼む
6. 解説はモジュールの指紋ごとに置き場に残し、同じ中身なら LLM を呼ばずに使い回す

LLM が担うのは、言葉にすることと、決まりで分けられなかった層の分類だけ。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from tansaku.application.ports import (
    AgentModel,
    CredentialStore,
    InsightStore,
    ScopeReader,
    ToolSpec,
)
from tansaku.application.usecases import architect_prompt as P
from tansaku.application.usecases import architecture, chat, guide, narrator
from tansaku.application.usecases import credentials as cred
from tansaku.application.usecases.roadmap import is_aside_module
from tansaku.domain import insight as D
from tansaku.domain.map import CodeMap, NodeKind

BATCH = 6
MAX_MODULES = 60
SOURCE_LINES = 160  # 材料に入れるソースの頭の行
README_LINES = 120
READ_LINES = 200  # read_source の 1 回の上限
READ_BUDGET = 6  # 1 回の頼みで read_source を使える回数
MAX_TURNS = 16
RETRIES = 1
PACK_LIMIT = 30
TASK_MARK = "<<材料>>"
_MAP_TOOLS = {"node", "callers", "find_nodes"}
_READMES = ("README.md", "README.rst", "README.txt", "README")

Reader = Callable[[str], str]

# 裏の仕事の手順（Issue #129）。並びと名前はプログラムが決め、画面はそのまま出す。
_STEPS = (
    ("consent", "許可と鍵を確かめる"),
    ("plan", "読むモジュールと順番を決め、材料を作る"),
    ("modules", f"Claude がモジュールを {BATCH} 個ずつ解説する"),
    ("verify", "解説がこのリポジトリと合うか確かめる（外れたら 1 回だけ頼み直す）"),
    ("overview", "全体像と機能の名前を書く"),
    ("chapters", "Claude が教科書の章ごとに、各ステップを説明する"),
    ("save", "保存してガイドに出す"),
)


def step_list(status: str = "waiting") -> list[dict[str, Any]]:
    """手順の一覧。status は済（done）・実行中（running）・待ち（waiting）・失敗（failed）。"""
    return [
        {"id": i, "label": label, "status": status, "note": None, "done": None, "total": None}
        for i, label in _STEPS
    ]


class Steps:
    """手順の状態を持ち、変わるたびに写しを知らせる。"""

    def __init__(self, notify: Callable[[list[dict[str, Any]]], None] | None) -> None:
        self.items = step_list()
        self.notify = notify

    def set(self, step: str, status: str | None = None, **kw: Any) -> None:
        item = next(s for s in self.items if s["id"] == step)
        if status is not None:
            item["status"] = status
        item.update(kw)
        if self.notify is not None:
            self.notify([dict(s) for s in self.items])

    def fail_running(self) -> None:
        for s in self.items:
            if s["status"] == "running":
                s["status"] = "failed"
        if self.notify is not None:
            self.notify([dict(s) for s in self.items])


class ConsentRequired(Exception):
    """このリポジトリのソースを LLM に送るかを、まだ決めていない。"""


def system_prompt() -> str:
    return P.SYSTEM


def plan(code_map: CodeMap, max_modules: int = MAX_MODULES) -> tuple[list[str], int]:
    """読むモジュールを決まった順に選ぶ。入口のあるもの → 使われる数の多いもの → 名前。

    テスト・見本・スパイクと、定義も入口も無いモジュール（空の __init__ など）は入れない。
    """
    by_id = {n.id: n for n in code_map.nodes}
    has_def: set[str] = set()
    for n in code_map.nodes:
        if n.parent and n.kind in (NodeKind.FUNCTION, NodeKind.CLASS):
            p = by_id.get(n.parent)
            if p is not None and p.kind is NodeKind.MODULE:
                has_def.add(p.id)
    entries = {architecture.module_of(e.node_id, by_id) for e in code_map.entry_points}
    used: dict[str, int] = {}
    for e in code_map.edges:
        if e.dst and e.dst in by_id:
            dst = architecture.module_of(e.dst, by_id)
            if dst != architecture.module_of(e.src, by_id):
                used[dst] = used.get(dst, 0) + 1
    mods = [
        n.id
        for n in code_map.nodes
        if n.kind is NodeKind.MODULE
        and not is_aside_module(n.id, n.path)
        and (n.id in has_def or n.id in entries)
    ]
    mods.sort(key=lambda m: (m not in entries, -used.get(m, 0), m))
    return mods[:max_modules], max(0, len(mods) - max_modules)


def _numbered(lines: list[str], start: int) -> str:
    return "\n".join(f"{start + i}|{t}" for i, t in enumerate(lines))


def module_pack(code_map: CodeMap, module_id: str, read: Reader | None) -> dict[str, Any]:
    """モジュールの材料。並びは決まっている。read が無ければソースは入れない。"""
    card = guide.module_card(code_map, module_id)
    by_id = {n.id: n for n in code_map.nodes}
    layer = card["layer"]
    eps = [
        {
            "id": e.node_id,
            "framework": e.framework,
            "kind": e.kind,
            "method": e.method,
            "path": e.path,
        }
        for e in sorted(code_map.entry_points, key=lambda e: (e.node_id, e.framework, e.kind))
        if architecture.module_of(e.node_id, by_id) == module_id
    ]
    pack: dict[str, Any] = {
        "id": module_id,
        "file": card["file"],
        "lines": card["line_end"],
        "program_layer": layer,
        "defs": [
            {k: d[k] for k in ("id", "kind", "name", "line", "methods", "callers")}
            for d in card["defs"][:PACK_LIMIT]
        ],
        "defs_total": len(card["defs"]),
        "uses": [u["module"] for u in card["uses"][:8]],
        "used_by": [u["module"] for u in card["used_by"][:8]],
        "externals": [x["package"] for x in card["externals"][:8]],
        "entries": eps[:PACK_LIMIT],
    }
    if read is not None:
        lines = read(card["file"]).splitlines()
        pack["source"] = _numbered(lines[:SOURCE_LINES], 1)
        pack["source_more_lines"] = max(0, len(lines) - SOURCE_LINES)
    return pack


@dataclass
class ReadBudget:
    left: int


def read_source_tool(code_map: CodeMap, read: Reader, budget: ReadBudget) -> ToolSpec:
    """地図にあるファイルの行を返す道具。1 回 READ_LINES 行まで、回数は budget まで。"""
    files = {n.path for n in code_map.nodes}

    def run(a: dict[str, Any]) -> dict[str, Any]:
        f = str(a.get("file", ""))
        if f not in files:
            return {"error": f"地図に無いファイル：{f}"}
        if budget.left <= 0:
            return {"error": "read_source を使える回数を使い切りました。材料から書いてください"}
        budget.left -= 1
        lines = read(f).splitlines()
        start = max(1, int(a.get("start", 1) or 1))
        end = min(
            len(lines), int(a.get("end", start + READ_LINES - 1) or 0), start + READ_LINES - 1
        )
        return {
            "file": f,
            "total": len(lines),
            "lines": _numbered(lines[start - 1 : end], start).split("\n"),
        }

    s = {"type": "string"}
    i = {"type": "integer"}
    return ToolSpec(
        "read_source",
        f"地図にあるファイルの行を読む（1 回 {READ_LINES} 行まで。行の頭に番号）",
        {"type": "object", "properties": {"file": s, "start": i, "end": i}, "required": ["file"]},
        run,
    )


def _tools(code_map: CodeMap, read: Reader | None) -> list[ToolSpec]:
    out = [t for t in chat.map_tools(code_map, []) if t.name in _MAP_TOOLS]
    if read is not None:
        out.append(read_source_tool(code_map, read, ReadBudget(READ_BUDGET)))
    return out


def _prompt(rules: str, task: dict[str, Any], problems: list[str]) -> str:
    parts = [rules]
    if problems:
        parts.append(
            "前の答えには次の問題がありました。直して、もう一度すべて書いてください：\n"
            + "\n".join(f"- {p}" for p in problems[:30])
        )
    parts.append(TASK_MARK + "\n" + json.dumps(task, ensure_ascii=False, indent=1))
    return "\n\n".join(parts)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _key(repo: str, name: str) -> str:
    return f"{repo}\0{name}"


def _digests(code_map: CodeMap, modules: list[str], read: Reader | None) -> dict[str, str]:
    path = {n.id: n.path for n in code_map.nodes}
    extras = {
        m: f"{D.PROMPT_VERSION}|" + ("map-only" if read is None else "src:" + _sha(read(path[m])))
        for m in modules
    }
    return D.module_digests(code_map, extras)


def _readme(read: Reader | None) -> str | None:
    if read is None:
        return None
    for name in _READMES:
        try:
            return "\n".join(read(name).splitlines()[:README_LINES])
        except (OSError, PermissionError):
            continue
    return None


def _overview_digest(digests: list[str], readme: str | None) -> str:
    return D.digest_of([D.PROMPT_VERSION, D.OVERVIEW_VERSION, *sorted(digests), _sha(readme or "")])


def _reader(store: InsightStore, repo: str, read: Reader) -> Reader | None:
    return read if store.consent(repo) is True else None


def _overview_task(code_map: CodeMap, roles: dict[str, str], readme: str | None) -> dict[str, Any]:
    by_id = {n.id: n for n in code_map.nodes}
    feats = architecture.features(code_map)
    task: dict[str, Any] = {
        "kind": "overview",
        "tree": [
            {k: t[k] for k in ("path", "all_files", "all_functions", "layer")}
            for t in guide.tree(code_map)
            if t["depth"] <= 2
        ][:40],
        "modules": [{"id": m, "role": r} for m, r in roles.items()][:80],
        "entries": [
            {
                "id": e.node_id,
                "framework": e.framework,
                "kind": e.kind,
                "method": e.method,
                "path": e.path,
            }
            for e in sorted(
                code_map.entry_points, key=lambda e: (e.framework, e.path or "", e.node_id)
            )
            if not is_aside_module(architecture.module_of(e.node_id, by_id))
        ][:40],
        "features": [
            {
                "id": f.id,
                "name": f.name,
                "framework": f.framework,
                "entries": len(f.entries),
                "sample": f.entries[:5],
            }
            for f in feats
        ],
    }
    if readme is not None:
        task["readme"] = readme
    return task


def done_note(plan: dict[str, int]) -> str:
    """章の説明を作り終えたときの文。頼む前の内訳と同じ言い方にする（Issue #210）。"""
    parts = []
    if plan.get("reused"):
        parts.append(f"前の説明をそのまま使う章 {plan['reused']}")
    if plan.get("rewrite"):
        parts.append(f"書き直した章 {plan['rewrite']}")
    if plan.get("new"):
        parts.append(f"初めて書いた章 {plan['new']}")
    return "・".join(parts) or "説明を書く章はありませんでした"


def plan_note(plan: dict[str, int]) -> str:
    """章の説明を頼む前の内訳（Issue #204）。数が戻って見えても、なぜ書き直すのかが分かるように。"""
    parts = []
    if plan.get("reused"):
        parts.append(f"前の説明をそのまま使う章 {plan['reused']}")
    if plan.get("rewrite"):
        parts.append(f"書き直す章 {plan['rewrite']}（コードか、その見せ方が変わったため）")
    if plan.get("new"):
        parts.append(f"初めて書く章 {plan['new']}")
    return "・".join(parts)


async def _ask_modules(
    code_map: CodeMap,
    model: AgentModel,
    env: dict[str, str],
    batch: list[str],
    read: Reader | None,
    known: set[str],
) -> tuple[list[D.ModuleInsight], int, int]:
    layers = architecture.module_layers(code_map)
    may_layer = {m for m in batch if layers.get(m) == architecture.UNCLASSIFIED}
    kept: list[D.ModuleInsight] = []
    dropped = 0
    todo = list(batch)
    problems: list[str] = []
    retried = 0
    for attempt in range(RETRIES + 1):
        if attempt:
            retried += len(todo)
        task = {"kind": "modules", "modules": [module_pack(code_map, m, read) for m in todo]}
        raw = await model.run(
            system=P.SYSTEM,
            prompt=_prompt(P.MODULE_RULES, task, problems),
            tools=_tools(code_map, read),
            env=env,
            schema=P.MODULES_SCHEMA,
            max_turns=MAX_TURNS,
        )
        got = D.check_modules(
            raw, todo, code_map, may_layer=may_layer, final=attempt == RETRIES, known=known
        )
        kept += got.items
        dropped += got.dropped
        todo, problems = got.failed, got.problems
        if not todo:
            break
    return kept, dropped, retried


async def build(
    code_map: CodeMap,
    model: AgentModel,
    store: InsightStore,
    creds: CredentialStore,
    *,
    repo: str,
    read: Reader,
    on_progress: Callable[[int, int], None] | None = None,
    on_steps: Callable[[list[dict[str, Any]]], None] | None = None,
    max_modules: int = MAX_MODULES,
    scopes: ScopeReader | None = None,
) -> dict[str, Any]:
    """解説を作って残し、view を返す。許可が無ければ ConsentRequired、認証が無ければ NoCredential。

    on_steps には、手順の状態が変わるたびに一覧の写しを渡す（Issue #129）。
    """
    steps = Steps(on_steps)
    try:
        return await _build(
            code_map,
            model,
            store,
            creds,
            steps,
            repo=repo,
            read=read,
            on_progress=on_progress,
            max_modules=max_modules,
            scopes=scopes,
        )
    except BaseException:
        steps.fail_running()
        raise


async def _build(
    code_map: CodeMap,
    model: AgentModel,
    store: InsightStore,
    creds: CredentialStore,
    steps: Steps,
    *,
    repo: str,
    read: Reader,
    on_progress: Callable[[int, int], None] | None,
    max_modules: int,
    scopes: ScopeReader | None = None,
) -> dict[str, Any]:
    steps.set("consent", "running")
    allow = store.consent(repo)
    if allow is None:
        raise ConsentRequired(repo)
    env = cred.sdk_env(creds)
    steps.set(
        "consent",
        "done",
        note="ソースの本文も送ります"
        if allow
        else "名前とつながりだけを送ります（ソースの本文は送りません）",
    )
    steps.set("plan", "running")
    src = read if allow else None
    planned, omitted = plan(code_map, max_modules)
    known = D.known_names(code_map)
    digests = _digests(code_map, planned, src)
    total = len(planned) + 1
    todo = [m for m in planned if store.get("module", _key(repo, m), digests[m]) is None]
    done = total - 1 - len(todo)
    reused = len(planned) - len(todo)
    steps.set(
        "plan",
        "done",
        note=f"{len(planned)} 個を読みます"
        + (f"（上限で {omitted} 個は読みません）" if omitted else ""),
    )

    def tick() -> None:
        if on_progress is not None:
            on_progress(done, total)

    tick()
    asks = (len(todo) + BATCH - 1) // BATCH
    reuse_note = f"・{reused} 個は前の解説を使い回し" if reused else ""
    checked = retried = dropped_all = 0

    def verify_note() -> str:
        return f"照らした {checked} 個・頼み直し {retried} 個・捨てた名前 {dropped_all} 個"

    if not todo:
        steps.set(
            "modules",
            "done",
            done=len(planned),
            total=len(planned),
            note="すべて前の解説を使い回し（Claude は呼びません）",
        )
        steps.set("verify", "done", note="前に照らした答えを使います")
    for n, i in enumerate(range(0, len(todo), BATCH), start=1):
        batch = todo[i : i + BATCH]
        steps.set(
            "modules",
            "running",
            done=reused + i,
            total=len(planned),
            note=f"{n} / {asks} 回目の頼み{reuse_note}",
        )
        kept, dropped, again = await _ask_modules(code_map, model, env, batch, src, known)
        checked += len(batch)
        retried += again
        dropped_all += dropped
        steps.set("verify", "running", note=verify_note())
        for k, m in enumerate(kept):
            payload = {"insight": D.module_json(m), "dropped": dropped if k == 0 else 0}
            store.put("module", _key(repo, m.module), digests[m.module], payload)
        done += len(batch)
        tick()
    if todo:
        steps.set(
            "modules",
            "done",
            done=len(planned),
            total=len(planned),
            note=f"{asks} 回の頼みで書きました{reuse_note}",
        )
        steps.set("verify", "done", note=verify_note())
    steps.set("overview", "running")
    readme = _readme(src)
    odigest = _overview_digest(list(digests.values()), readme)
    if store.get("overview", _key(repo, "repo"), odigest) is not None:
        steps.set("overview", "done", note="前の全体像を使い回し（Claude は呼びません）")
    else:
        roles: dict[str, str] = {}
        for mod in planned:
            saved = store.get("module", _key(repo, mod), digests[mod])
            if saved:
                roles[mod] = saved["insight"]["role"]
        task = _overview_task(code_map, roles, readme)
        fids = [f["id"] for f in task["features"]]
        problems: list[str] = []
        result = D.CheckedOverview()
        for attempt in range(RETRIES + 1):
            raw = await model.run(
                system=P.SYSTEM,
                prompt=_prompt(P.OVERVIEW_RULES, task, problems),
                tools=_tools(code_map, src),
                env=env,
                schema=P.OVERVIEW_SCHEMA,
                max_turns=MAX_TURNS,
            )
            result = D.check_overview(raw, code_map, fids, final=attempt == RETRIES, known=known)
            if not result.problems:
                break
            problems = result.problems
        if result.overview is not None:
            store.put(
                "overview",
                _key(repo, "repo"),
                odigest,
                {
                    "overview": D.overview_json(result.overview),
                    "features": {f.feature: D.feature_json(f) for f in result.features},
                    "dropped": result.dropped,
                },
            )
        steps.set(
            "overview",
            "done",
            note=f"機能 {len(result.features)} 個に名前を付けました"
            if result.overview is not None
            else "全体像がこのリポジトリと合わなかったので、出しません",
        )
    steps.set("chapters", "running")

    def chapter_tick(i: int, n: int) -> None:
        steps.set("chapters", "running", done=i, total=n)

    def chapter_plan(plan: dict[str, int]) -> None:
        steps.set("chapters", "running", note=plan_note(plan))

    ov = store.get(
        "overview", _key(repo, "repo"), _overview_digest(list(digests.values()), _readme(src))
    )
    names = {k: v["name"] for k, v in (ov or {}).get("features", {}).items()}
    told = await narrator.narrate(
        code_map,
        model,
        store,
        env,
        repo=repo,
        read=src,
        scopes=scopes,
        feature_names=names,
        on_chapter=chapter_tick,
        on_plan=chapter_plan,
    )
    steps.set(
        "chapters",
        "done",
        note=done_note({k: told[k] for k in ("reused", "rewrite", "new")}),
    )
    steps.set("save", "running")
    done = total
    tick()
    out = view(code_map, store, repo=repo, read=read, max_modules=max_modules, scopes=scopes)
    steps.set("save", "done", note="画面に出しました")
    out["steps"] = [dict(s) for s in steps.items]
    return out


def view(
    code_map: CodeMap,
    store: InsightStore,
    *,
    repo: str,
    read: Reader,
    max_modules: int = MAX_MODULES,
    status: str | None = None,
    error: str | None = None,
    steps: list[dict[str, Any]] | None = None,
    scopes: ScopeReader | None = None,
) -> dict[str, Any]:
    """今ある解説。中身が変わったモジュールの古い解説は出さない。

    全体像はあっても教科書の章の文が足りなければ、状態は partial（途中まで）にする。
    作っているあいだ（running）は数えない（毎回すべての章を見るのは重い）。
    """
    consent = store.consent(repo)
    planned, omitted = plan(code_map, max_modules)
    modules: dict[str, Any] = {}
    overview = None
    features: dict[str, Any] = {}
    dropped = 0
    if consent is not None:
        src = _reader(store, repo, read)
        digests = _digests(code_map, planned, src)
        for m in planned:
            got = store.get("module", _key(repo, m), digests[m])
            if got:
                modules[m] = got["insight"]
                dropped += int(got.get("dropped", 0))
        ov = store.get(
            "overview", _key(repo, "repo"), _overview_digest(list(digests.values()), _readme(src))
        )
        if ov:
            overview, features = ov["overview"], ov["features"]
            dropped += int(ov.get("dropped", 0))
    done = len(modules) + (1 if overview else 0)
    total = len(planned) + 1
    if status is None:
        status = "done" if consent is not None and overview is not None else "idle"
    chapters = None
    if consent is not None and status != "running":
        chapters = narrator.written(
            code_map, store, repo=repo, read=_reader(store, repo, read), scopes=scopes
        )
        if status == "done" and chapters["done"] < chapters["total"]:
            status = "partial"
    if steps is None:
        steps = step_list("done" if status == "done" else "waiting")
    return {
        "consent": consent,
        "status": status,
        "steps": steps,
        "progress": {"done": done, "total": total},
        "chapters": chapters,
        "error": error,
        "overview": overview,
        "modules": modules,
        "features": features,
        "dropped": dropped,
        "omitted": omitted,
        "source_sent": consent is True,
        "prompt_version": D.PROMPT_VERSION,
    }

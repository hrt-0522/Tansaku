"""画面のチャット（ADR 0035）。答えは地図への問い合わせ（道具）だけから作る。

- 道具は地図を引くだけ。名前・つながり・ファイルと行を返す
- ソースの本文は、リポジトリごとの送信許可があるときだけ read_source で読む（U-03・Issue #263）
- 答えには AI の印（origin="llm"）、使った問い合わせ、出てきた点、挙げた場所（地図にあるか）を付ける
- LLM の認証が無ければ呼ばない（NoCredential）。手元のログインには落ちない
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from tansaku.application.ports import ChatModel, CredentialStore, ToolSpec
from tansaku.application.usecases import credentials as cred
from tansaku.application.usecases import operations as ops
from tansaku.application.usecases.source_tool import (
    READ_BUDGET,
    ReadBudget,
    Reader,
    read_source_tool,
)
from tansaku.application.usecases.zoom import ZoomNotReady
from tansaku.domain.map import CodeMap, EdgeKind

MAX_QUESTION = 2000
MAX_HISTORY = 6
LIMIT = 30
FLOW_ROWS = 60
_INBOUND = frozenset({EdgeKind.CALLS, EdgeKind.DEPENDS, EdgeKind.REFERENCES})
_CITE = re.compile(r"([\w./-]+\.py):(\d+)")

_SYSTEM = """あなたは Tansaku の案内役です。利用者が読んでいるリポジトリについて、日本語で短く答えます。

決まり：
- 答えは、渡した道具（コードの地図への問い合わせ）の結果だけから作る。地図に無いことは足さない
- 地図で答えられないときは、そう言う。推しはかるときは「地図からの推測」とはっきり書く
- 関数やクラスを挙げるときは、ファイルと行を `path/to/file.py:12` の形で付ける
{source_rule}
- 結べない呼び出し（unresolved）や候補（candidate）は、そうと分かるように書く

答え方（利用者は画面の横の狭い欄で読む）：
- 最初の 1 文で結論を言う。前置き・問いのくり返し・まとめの言い直しはしない
- 全体で 5 行ほどまでにする。足りないときは「もっと知りたければ聞いてください」で止める
- 箇条書きは 3 つまで。見出しは付けない
- 使った問い合わせの説明はしない（画面が別に出す）
"""

_NO_SOURCE = "- コードの本文は見られない。名前・つながり・場所から答える"
_WITH_SOURCE = (
    "- コードの本文は read_source で読める（地図にあるファイルだけ、回数に上限がある）。"
    "何をしているか・なぜそうなっているかを聞かれたら、地図で場所を探してから本文を読んで答える。"
    "読んだところは `path/to/file.py:12` の形で挙げる"
)

SYSTEM = _SYSTEM.format(source_rule=_NO_SOURCE)  # 本文を読めないとき
SYSTEM_WITH_SOURCE = _SYSTEM.format(source_rule=_WITH_SOURCE)  # 送信許可があるとき


def map_tools(code_map: CodeMap, log: list[dict[str, Any]]) -> list[ToolSpec]:
    """地図への問い合わせの道具。呼ばれたら log に名前と引数を足す。"""
    by_id = {n.id: n for n in code_map.nodes}

    def loc(i: str) -> dict[str, Any]:
        n = by_id[i]
        return {"id": n.id, "kind": str(n.kind), "file": n.path, "line": n.line_start}

    def find_nodes(a: dict[str, Any]) -> dict[str, Any]:
        q = str(a.get("query", "")).lower()
        hits = sorted(
            (n for n in code_map.nodes if q and (q in n.id.lower() or q in n.name.lower())),
            key=lambda n: (n.name.lower() != q, len(n.id), n.id),
        )
        return {"total": len(hits), "items": [loc(n.id) for n in hits[:LIMIT]]}

    def node(a: dict[str, Any]) -> dict[str, Any]:
        i = str(a.get("id", ""))
        if i not in by_id:
            return {"error": f"地図に無い点：{i}"}
        out = [e for e in code_map.edges if e.src == i and e.kind in _INBOUND]
        children = [n.id for n in code_map.nodes if n.parent == i]
        return {
            **loc(i),
            "parent": by_id[i].parent,
            "line_end": by_id[i].line_end,
            "children": children[:LIMIT],
            "children_total": len(children),
            "calls": [
                {
                    "dst": e.dst,
                    "status": str(e.status),
                    "raw": e.raw,
                    "target": e.target,
                    "line": e.line,
                }
                for e in out[:LIMIT]
            ],
            "calls_total": len(out),
            "callers_total": sum(1 for e in code_map.edges if e.dst == i and e.kind in _INBOUND),
        }

    def callers(a: dict[str, Any]) -> dict[str, Any]:
        i = str(a.get("id", ""))
        if i not in by_id:
            return {"error": f"地図に無い点：{i}"}
        inc = [e for e in code_map.edges if e.dst == i and e.kind in _INBOUND]
        items = [
            {"src": e.src, "kind": str(e.kind), "status": str(e.status), "line": e.line}
            for e in inc
        ]
        return {"total": len(items), "items": items[:LIMIT]}

    def entries(a: dict[str, Any]) -> dict[str, Any]:
        fw = a.get("framework")
        return ops.entries(code_map, framework=str(fw) if fw else None, limit=50)

    def flow(a: dict[str, Any]) -> dict[str, Any]:
        entry = str(a.get("entry", ""))
        zoom = int(a.get("zoom", 1))
        try:
            v = ops.flow_view(code_map, entry, zoom=zoom)
        except KeyError:
            return {"error": f"地図に無い入口：{entry}"}
        except ZoomNotReady as e:
            return {"error": str(e)}
        rows = v["rows"]
        return {**v, "rows": rows[:FLOW_ROWS], "rows_total": len(rows)}

    def io(a: dict[str, Any]) -> dict[str, Any]:
        entry = str(a.get("entry", ""))
        try:
            return ops.io_view(code_map, entry)
        except KeyError:
            return {"error": f"地図に無い入口：{entry}"}

    def logged(
        name: str, fn: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> Callable[[dict[str, Any]], dict[str, Any]]:
        def run(a: dict[str, Any]) -> dict[str, Any]:
            got = fn(a)
            log.append({"tool": name, "args": a, "result": got})
            return got

        return run

    s = {"type": "string"}
    specs = [
        (
            "find_nodes",
            "名前の一部で点（モジュール・クラス・関数）を探す",
            {"query": s},
            ["query"],
            find_nodes,
        ),
        ("node", "点の場所・中の点・呼ぶ先（状態つき）・呼ばれる数", {"id": s}, ["id"], node),
        ("callers", "点を呼ぶ・頼る元", {"id": s}, ["id"], callers),
        ("entries", "入口の一覧（フレームワークで絞れる）", {"framework": s}, [], entries),
        (
            "flow",
            "入口からの流れ。zoom 1 は層をまたぐ呼び出しだけ、2 は全部",
            {"entry": s, "zoom": {"type": "integer", "enum": [1, 2]}},
            ["entry"],
            flow,
        ),
        (
            "io",
            "入口の受け取るもの・頼る中のモジュール・外のライブラリ",
            {"entry": s},
            ["entry"],
            io,
        ),
        (
            "features",
            "機能の一覧（入口のまとまり）",
            {},
            [],
            lambda _a: ops.features_view(code_map),
        ),
        ("layers", "層ごとのモジュールと層の違反", {}, [], lambda _a: ops.layers_view(code_map)),
    ]
    return [
        ToolSpec(
            name,
            desc,
            {"type": "object", "properties": props, "required": req},
            logged(name, fn),
        )
        for name, desc, props, req, fn in specs
    ]


def chat_tools(code_map: CodeMap, log: list[dict[str, Any]], read: Reader | None) -> list[ToolSpec]:
    """チャットに渡す道具。地図の道具に、許可があれば（read が有れば）本文を読む道具を足す。"""
    tools = map_tools(code_map, log)
    if read is None:
        return tools
    src = read_source_tool(code_map, read, ReadBudget(READ_BUDGET))

    def run(a: dict[str, Any]) -> dict[str, Any]:
        got = src.run(a)
        log.append({"tool": src.name, "args": a, "result": got})
        return got

    return [*tools, ToolSpec(src.name, src.description, src.input_schema, run)]


def _prompt(question: str, context: dict[str, Any], history: list[dict[str, str]]) -> str:
    parts = []
    shown = {k: v for k, v in context.items() if v not in (None, "")}
    if shown:
        parts.append("今見ているもの：" + "、".join(f"{k}={v}" for k, v in shown.items()))
    for h in history[-MAX_HISTORY:]:
        who = "利用者" if h.get("role") == "user" else "あなた"
        parts.append(f"{who}（前）：{str(h.get('text', ''))[:MAX_QUESTION]}")
    parts.append(f"利用者：{question}")
    return "\n\n".join(parts)


def _ids(value: Any, known: set[str], out: set[str]) -> None:
    if isinstance(value, str):
        if value in known:
            out.add(value)
    elif isinstance(value, dict):
        for v in value.values():
            _ids(v, known, out)
    elif isinstance(value, list):
        for v in value:
            _ids(v, known, out)


async def ask(
    code_map: CodeMap,
    model: ChatModel,
    store: CredentialStore | None,
    question: str,
    *,
    context: dict[str, Any] | None = None,
    history: list[dict[str, str]] | None = None,
    read: Reader | None = None,
) -> dict[str, Any]:
    """質問に、地図への問い合わせから答える。read は送信許可があるときだけ渡す（本文を読む）。"""
    q = question.strip()
    if not q or len(q) > MAX_QUESTION:
        raise ValueError(f"質問は 1〜{MAX_QUESTION} 文字にしてください")
    env = cred.sdk_env(store) if store is not None else {}  # 無ければ NoCredential。LLM は呼ばない
    log: list[dict[str, Any]] = []
    tools = chat_tools(code_map, log, read)
    system = SYSTEM if read is None else SYSTEM_WITH_SOURCE
    text = await model.ask(
        system=system, prompt=_prompt(q, context or {}, history or []), tools=tools, env=env
    )
    known = {n.id for n in code_map.nodes}
    nodes: set[str] = set()
    for item in log:
        _ids(item["result"], known, nodes)
    files = {n.path for n in code_map.nodes}
    cited = [
        {"file": f, "line": int(line), "known": f in files}
        for f, line in dict.fromkeys(_CITE.findall(text))
    ]
    return {
        "answer": text,
        "origin": "llm",
        "queries": [{"tool": i["tool"], "args": i["args"]} for i in log],
        "nodes": sorted(nodes),
        "cited": cited,
        "source_sent": read is not None,
    }

"""教科書の語り役（Narrator）：機能の章ごとに、各歩の説明と章のまとめを LLM に頼む（Issue #145）。

流れはプログラムが決める（ADR 0044 と同じ作り）：
1. 章と歩みは教科書（course）が決める。頼むのは、その章で説明する歩み（explain）だけ
2. 歩みごとの材料（呼ぶ側・分かれ道・出口・外の呼び出し・許可があれば関数の本文）を決まった形で作る
3. 答えの形を JSON Schema で固定し、地図と照らす（domain.narration）。外れたら問題を添えて 1 回頼み直す
4. 説明は章の指紋（歩みの並びと本文）ごとに置き場に残し、同じ中身なら LLM を呼ばずに使い回す
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from tansaku.application.ports import AgentModel, InsightStore, ScopeReader
from tansaku.application.usecases import narrator_prompt as P
from tansaku.application.usecases.course import EXPLAIN, Chapter, chapter_outline, course
from tansaku.domain import insight as D
from tansaku.domain import narration as N
from tansaku.domain.map import CodeMap

TASK_MARK = "<<材料>>"
MAX_ASKED = 40  # 1 章で説明を頼む歩みの上限（超えた分は説明なし。数を出す）
FUNC_LINES = 60  # 材料に入れる関数の本文の行
MAX_TURNS = 4
RETRIES = 1
KIND = "chapter"

Reader = Callable[[str], str]


def _key(repo: str, entry: str) -> str:
    return f"{repo}\0chapter:{entry}"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _lines(read: Reader | None, path: str, start: int, end: int) -> str | None:
    if read is None:
        return None
    try:
        text = read(path)
    except (OSError, KeyError):
        return None
    lines = text.splitlines()[start - 1 : min(end, start - 1 + FUNC_LINES)]
    return "\n".join(f"{start + i}|{t}" for i, t in enumerate(lines))


def _rows(
    chapter: Chapter, read: Reader | None, scopes: ScopeReader | None
) -> list[dict[str, Any]]:
    if read is not None and scopes is not None:
        return chapter_outline(chapter, read, scopes)
    return [asdict(s) for s in chapter.steps]


def chapter_pack(
    chapter: Chapter, read: Reader | None, scopes: ScopeReader | None
) -> dict[str, Any]:
    """章の材料。並びは決まっている。read が無ければ本文は入れない。"""
    rows = _rows(chapter, read, scopes)
    asked = [r["order"] for r in rows if r["status"] == EXPLAIN][:MAX_ASKED]
    steps = []
    for r in rows:
        item: dict[str, Any] = {
            "step": r["order"],
            "id": r["node_id"],
            "kind": r["kind"],
            "depth": r["depth"],
            "via": r["via"],
            "status": r["status"],
        }
        if r.get("branch"):
            item["branch"] = r["branch"]["label"]
        if r["status"] == EXPLAIN:
            item["exits"] = [x["text"] for x in r.get("exits", [])]
            item["branches"] = [b["label"] for b in r.get("blocks", [])]
            item["outside"] = [o["raw"] for o in r["outside"]][:12]
            src = _lines(read, r["file"], r["line"], r["line_end"]) if r["order"] in asked else None
            if src is not None:
                item["source"] = src
        else:
            item["ref"] = r["ref"]
        steps.append(item)
    return {
        "kind": "chapter",
        "chapter": chapter.title,
        "entry": chapter.entry,
        "asked": asked,
        "asked_omitted": max(0, sum(1 for r in rows if r["status"] == EXPLAIN) - len(asked)),
        "steps": steps,
    }


def _digest(pack: dict[str, Any], sent: bool) -> str:
    body = json.dumps(pack, ensure_ascii=False, sort_keys=True)
    return D.digest_of([N.NARRATOR_VERSION, "src" if sent else "map-only", _sha(body)])


def _prompt(task: dict[str, Any], problems: list[str]) -> str:
    parts = [P.RULES]
    if problems:
        parts.append(
            "前の答えには次の問題がありました。直して、もう一度すべて書いてください：\n"
            + "\n".join(f"- {p}" for p in problems[:30])
        )
    parts.append(TASK_MARK + "\n" + json.dumps(task, ensure_ascii=False, indent=1))
    return "\n\n".join(parts)


def feature_chapters(code_map: CodeMap) -> list[Chapter]:
    return [ch for ch in course(code_map).chapters if ch.kind == "feature"]


async def narrate(
    code_map: CodeMap,
    model: AgentModel,
    store: InsightStore,
    env: dict[str, str],
    *,
    repo: str,
    read: Reader | None,
    scopes: ScopeReader | None,
    on_chapter: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """機能の章ごとに説明を作って残す。read が None ならソースの本文は送らない。"""
    chapters = feature_chapters(code_map)
    known = D.known_names(code_map)
    asked_total = reused = retried = 0
    for i, ch in enumerate(chapters, start=1):
        assert ch.entry is not None
        pack = chapter_pack(ch, read, scopes)
        digest = _digest(pack, read is not None)
        if store.get(KIND, _key(repo, ch.entry), digest) is not None:
            reused += 1
        elif pack["asked"]:
            problems: list[str] = []
            got = N.CheckedChapter()
            for attempt in range(RETRIES + 1):
                if attempt:
                    retried += 1
                raw = await model.run(
                    system=P.SYSTEM,
                    prompt=_prompt(pack, problems),
                    tools=[],
                    env=env,
                    schema=P.SCHEMA,
                    max_turns=MAX_TURNS,
                )
                got = N.check_chapter(raw, pack["asked"], known, final=attempt == RETRIES)
                if not got.problems:
                    break
                problems = got.problems
            store.put(KIND, _key(repo, ch.entry), digest, N.chapter_json(got))
            asked_total += 1
        if on_chapter is not None:
            on_chapter(i, len(chapters))
    return {"chapters": len(chapters), "asked": asked_total, "reused": reused, "retried": retried}


def attach(
    view: dict[str, Any],
    chapter: Chapter,
    store: InsightStore,
    *,
    repo: str,
    read: Reader,
    scopes: ScopeReader | None = None,
) -> dict[str, Any]:
    """章の見た目（course_chapter_view の形）に、残っている説明を付ける。中身が変わっていたら付けない。"""
    consent = store.consent(repo)
    if chapter.entry is None or consent is None:
        return view
    src = read if consent else None
    digest = _digest(chapter_pack(chapter, src, scopes), src is not None)
    saved = store.get(KIND, _key(repo, chapter.entry), digest)
    if not saved:
        return view
    texts = saved.get("steps", {})
    steps = []
    for s in view["steps"]:
        t = texts.get(str(s["order"]))
        steps.append({**s, "text": t} if t else s)
    narration = {
        "summary": saved.get("summary"),
        "summary_unverified": saved.get("summary_unverified", []),
        "origin": "llm",
    }
    return {**view, "steps": steps, "narration": narration}

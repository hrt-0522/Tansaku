"""教科書の各歩の説明（Narrator の出力）と、それを地図と照らす決まり（Issue #145・ADR 0049）。

ADR 0044 の照らし方と同じ：形・長さ・日本語をプログラムが確かめ、文の中の `名前` は地図にあるものだけ。
外れたら 1 回だけ頼み直し、最後の回は印（unverified）を付けて残す。どの説明にも AI の印を付けて出す。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from tansaku.domain.insight import _text, unknown_terms

NARRATOR_VERSION = "narrator-1"  # 頼み方を変えたら上げる。上げると作り直す
MAX_STEP_TEXT = 240
MAX_CHAPTER_SUMMARY = 300


@dataclass(frozen=True)
class StepText:
    step: int
    text: str
    unverified: tuple[str, ...] = ()


@dataclass
class CheckedChapter:
    summary: str | None = None
    summary_unverified: tuple[str, ...] = ()
    steps: list[StepText] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def check_chapter(
    raw: Any, asked: Sequence[int], known: set[str], *, final: bool
) -> CheckedChapter:
    """章のまとめと各歩の説明を照らす。asked は説明を頼んだ歩みの番号。"""
    got = CheckedChapter()
    if not isinstance(raw, dict) or not isinstance(raw.get("steps"), list):
        got.problems.append("答えの形が違う：summary と steps の並びが要る")
        return got
    problems: list[str] = []
    summary = _text(raw, "summary", MAX_CHAPTER_SUMMARY, "summary", problems)
    if summary is not None:
        unknown = unknown_terms(summary, known)
        if unknown and not final:
            problems.append(f"summary：地図に無い名前を書いている：{'・'.join(unknown)}")
            summary = None
        else:
            got.summary_unverified = tuple(unknown)
    got.summary = summary
    seen: set[int] = set()
    texts: list[StepText] = []
    for item in raw["steps"]:
        if not isinstance(item, dict):
            problems.append("答えの形が違う：steps の中身は object")
            continue
        n = item.get("step")
        if not isinstance(n, int) or n not in asked:
            problems.append(f"頼んでいない歩み：{n}")
            continue
        if n in seen:
            problems.append(f"同じ歩みが 2 回ある：{n}")
            continue
        seen.add(n)
        mine: list[str] = []
        text = _text(item, "text", MAX_STEP_TEXT, f"歩み {n}", mine)
        if text is None:
            problems += mine
            continue
        unknown = unknown_terms(text, known)
        if unknown and not final:
            problems.append(f"歩み {n}：地図に無い名前を書いている：{'・'.join(unknown)}")
            continue
        texts.append(StepText(n, text, tuple(unknown)))
    for n in asked:
        if n not in seen:
            problems.append(f"答えの無い歩み：{n}")
    got.problems = problems
    # 問題がある回は、最後の回でなければ全部を頼み直す（揃った章にするため）
    got.steps = sorted(texts, key=lambda t: t.step) if (final or not problems) else []
    return got


def chapter_json(c: CheckedChapter) -> dict[str, Any]:
    return {
        "summary": c.summary,
        "summary_unverified": list(c.summary_unverified),
        "steps": {
            str(t.step): {"text": t.text, "unverified": list(t.unverified), "origin": "llm"}
            for t in c.steps
        },
        "origin": "llm",
    }

"""章の終わりの確認の問題（Issue #224）。

問題と正解は、教科書のステップとコードの事実（分かれ道・出口・ほかの章で使うか）から作る。
LLM は使わない。選択肢の並びは章と問題ごとに決まった並びにする（開くたびに変わらない）。
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Iterable
from itertools import pairwise
from typing import Any

from tansaku.application.usecases.course import EXPLAIN, SHARED, Chapter, Course, Step

MAX_QUESTIONS = 5
_CHOICES = 4  # 1 問の選択肢の数の上限


def _rng(*parts: str) -> random.Random:
    seed = hashlib.blake2b("\0".join(parts).encode(), digest_size=8).hexdigest()
    return random.Random(seed)


def _names(ids: Iterable[str]) -> dict[str, str]:
    """点の id → 画面に出す名前。最後の部分が重なるものは、1 つ前の部分も付ける。"""
    ids = list(dict.fromkeys(ids))
    last: dict[str, int] = {}
    for i in ids:
        k = i.rsplit(".", 1)[-1]
        last[k] = last.get(k, 0) + 1
    out = {}
    for i in ids:
        k = i.rsplit(".", 1)[-1]
        # __init__ などは、どのクラスのものか分かるように前の部分を付ける
        short = last[k] == 1 and not k.startswith("__")
        out[i] = k if short else ".".join(i.split(".")[-2:])
    return out


def _question(
    chapter: Chapter,
    qid: str,
    kind: str,
    prompt: str,
    right: list[str],
    wrong: list[str],
    step: int,
    explain: str,
) -> dict[str, Any] | None:
    right = list(dict.fromkeys(right))
    wrong = [w for w in dict.fromkeys(wrong) if w not in right]
    rng = _rng(chapter.id, qid)
    rng.shuffle(wrong)
    keep = right[: _CHOICES - 1]
    wrong = wrong[: _CHOICES - len(keep)]
    if not keep or len(keep) + len(wrong) < 3 or not wrong:
        return None
    choices = keep + wrong
    rng.shuffle(choices)
    return {
        "id": qid,
        "kind": kind,
        "prompt": prompt,
        "choices": choices,
        "answer": sorted(choices.index(r) for r in keep),
        "multi": len(keep) > 1,
        "step": step,
        "explain": explain,
    }


def chapter_checks(
    chapter: Chapter, c: Course, rows: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """機能の章の確認の問題。rows は chapter_outline の形（分かれ道と出口があれば、その問題も出す）。

    種類：impact（変えると響く章）・uses（入口が直接使うもの）・branch（どの文の中で呼ばれるか）・exit（関数から出る行）・
    order（次に呼ばれる関数）。1 章に MAX_QUESTIONS 問まで。作れない種類は出さない。
    """
    if chapter.kind != "feature" or not chapter.steps:
        return []
    steps = chapter.steps
    rows_by_order = {r["order"]: r for r in rows or []}
    funcs = [s for s in steps if s.kind == "function"]
    names = _names([s.node_id for s in steps])
    out: list[dict[str, Any]] = []

    # 変えると響く章（変更の見当）
    used_in: dict[str, list[Chapter]] = {}
    for ch in c.chapters:
        if ch.kind != "feature":
            continue
        for s in ch.steps:
            got = used_in.setdefault(s.node_id, [])
            if not got or got[-1].id != ch.id:
                got.append(ch)
    others = [ch for ch in c.chapters if ch.kind == "feature" and ch.id != chapter.id]
    impact = sorted(
        (
            s
            for s in funcs
            if s.depth > 0 and s.status in (EXPLAIN, SHARED) and len(used_in[s.node_id]) > 1
        ),
        key=lambda s: (-len(used_in[s.node_id]), s.order),
    )
    if impact:
        s = impact[0]
        hit = [ch for ch in used_in[s.node_id] if ch.id != chapter.id]
        miss = [ch for ch in others if ch not in hit]
        q = _question(
            chapter,
            f"impact-{s.order}",
            "impact",
            f"`{names[s.node_id]}` を書き換えると、この章のほかに影響が出る章はどれですか。"
            "当てはまるものを全部選んでください。",
            [_title(ch) for ch in _pick(hit, chapter.id, 2)],
            [_title(ch) for ch in miss],
            s.order,
            f"`{names[s.node_id]}` は、この章のほかに {len(hit)} 章で使われています。"
            "共通して使う関数を変えるときは、使う側の章もすべて確かめます。",
        )
        if q:
            out.append(q)

    # 入口が直接使うもの（どの部品に頼っているか）
    head = steps[0]
    direct = [s for s in steps if s.via == head.node_id and s.depth == 1]
    mine = {s.node_id for s in steps}
    elsewhere = [
        s.node_id
        for ch in others
        for s in ch.steps
        if s.node_id not in mine and s.kind in ("function", "class") and s.depth > 0
    ]
    if direct:
        label = _names([*mine, *elsewhere])
        q = _question(
            chapter,
            f"uses-{head.order}",
            "uses",
            f"`{names[head.node_id]}` が直接呼んだり使ったりしているものはどれですか。"
            "当てはまるものを全部選んでください。",
            [label[s.node_id] for s in _first(direct, chapter.id, 2)],
            [label[x] for x in elsewhere if label[x] not in {label[d.node_id] for d in direct}],
            direct[0].order,
            "入口の関数がすぐ下で頼っている部品です。"
            + "・".join(f"`{label[s.node_id]}`" for s in direct)
            + " を使います。",
        )
        if q:
            out.append(q)

    # どの分かれ道で呼ばれるか
    for s in steps:
        r = rows_by_order.get(s.order, {})
        b = r.get("branch")
        parent = next((p for p in steps if p.node_id == s.via and p.order < s.order), None)
        if not b or parent is None:
            continue
        labels = [x["label"] for x in rows_by_order.get(parent.order, {}).get("blocks", [])]
        q = _question(
            chapter,
            f"branch-{s.order}",
            "branch",
            f"`{names[parent.node_id]}` の中で、`{names[s.node_id]}` が呼ばれるのは、"
            "どの文（if・for・try など）の中ですか。",
            [b["label"]],
            labels,
            s.order,
            f"{b['line']} 行目の `{b['label']}` の中で呼ばれます。"
            "if なら条件によっては呼ばれず、for なら何度も呼ばれます。",
        )
        if q:
            out.append(q)
            break

    # 関数から出る行（例外を先に）
    exits = {
        s.order: rows_by_order.get(s.order, {}).get("exits", [])
        for s in funcs
        if s.status == EXPLAIN
    }
    for s in sorted(
        (s for s in funcs if exits.get(s.order)),
        key=lambda s: (not any(x["kind"] == "raise" for x in exits[s.order]), s.order),
    ):
        mine = exits[s.order]
        pick = next((x for x in mine if x["kind"] == "raise"), mine[0])
        texts = {x["text"] for x in mine}
        wrong = [
            x["text"]
            for o, xs in exits.items()
            if o != s.order
            for x in xs
            if x["text"] not in texts
        ]
        q = _question(
            chapter,
            f"exit-{s.order}",
            "exit",
            f"`{names[s.node_id]}` の中にある行はどれですか。",
            [pick["text"]],
            wrong,
            s.order,
            f"{pick['line']} 行目にあります。関数から出る行（return・raise）を見ると、"
            "呼ぶ側が何を受け取るか、どこで止まるかが分かります。",
        )
        if q:
            out.append(q)
            break

    # 次に呼ばれる関数（同じ関数の中で、呼ぶ順番）
    children: dict[str, list[Step]] = {}
    for s in funcs:
        # 依存（Depends）や型として使うものは「呼ぶ順番」と言いにくいので、関数の呼び出しだけ
        if s.via is not None and s.edge in (None, "calls"):
            children.setdefault(s.via, []).append(s)
    for via, kids in list(children.items()):
        # 同じ行の呼び出し（f(g()) や、どれが呼ばれるか候補が複数あるもの）は順番を問わない
        lines = [k.call_line for k in kids]
        children[via] = [k for k in kids if lines.count(k.call_line) == 1]
    pairs = [
        (via, a, b)
        for via, kids in children.items()
        for a, b in pairwise(kids)
        if a.node_id != b.node_id
    ]
    for via, a, b in pairs[:2]:
        skip = {a.node_id, b.node_id, via}
        wrong = [x.node_id for x in children[via] if x.node_id not in skip]
        wrong += [x.node_id for x in funcs if x.node_id not in skip]
        q = _question(
            chapter,
            f"order-{b.order}",
            "order",
            f"`{names[via]}` の中で、`{names[a.node_id]}` の次に呼ばれる関数はどれですか。",
            [names[b.node_id]],
            [names[x] for x in wrong],
            b.order,
            f"ステップ {a.order} の `{names[a.node_id]}` のあと、"
            f"ステップ {b.order} で `{names[b.node_id]}` が呼ばれます。",
        )
        if q:
            out.append(q)
    return out[:MAX_QUESTIONS]


def _title(ch: Chapter) -> str:
    return f"第 {ch.order} 章 {ch.title}"


def _pick(chs: list[Chapter], seed: str, n: int) -> list[Chapter]:
    """正解の章が多いときは、決まった並びで n 個に絞る。"""
    chs = list(chs)
    _rng(seed, "pick").shuffle(chs)
    return sorted(chs[:n], key=lambda ch: ch.order)


def _first(steps: list[Step], seed: str, n: int) -> list[Step]:
    """正解が多いときは、決まった並びで n 個に絞る（ステップの順に並べ直す）。"""
    xs = list(steps)
    _rng(seed, "first").shuffle(xs)
    return sorted(xs[:n], key=lambda s: s.order)

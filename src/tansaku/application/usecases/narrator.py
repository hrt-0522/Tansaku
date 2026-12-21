"""教科書の語り役（Narrator）：本の文を LLM に頼む（Issue #145・#152）。

流れはプログラムが決める（ADR 0044 と同じ作り）：
1. 本の前半（第 0〜2 章：このプロダクトについて・全体の作り・大事なデータ）を 1 回頼む
2. 機能の章ごとに 1 回頼む。各ステップの文を頼むのは、その章で初めて出る関数（explain）だけ
3. 頼むときの情報（README・機能・入口・呼ばれる順・分かれ道・出口・外の呼び出し・許可があればソース）は決まった形
4. 答えの形を JSON Schema で固定し、確かめる（domain.narration）。外れたら問題を添えて 1 回頼み直す
5. 文は情報の指紋ごとに置き場に残し、同じ中身なら LLM を呼ばずに使い回す
"""

from __future__ import annotations

import asyncio
import builtins
import hashlib
import json
import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any

from tansaku.application.ports import (
    AgentModel,
    GenerationError,
    InsightStore,
    LlmFailed,
    ScopeReader,
)
from tansaku.application.usecases import architecture, chapter_context
from tansaku.application.usecases import definitions as defs
from tansaku.application.usecases import narrator_prompt as P
from tansaku.application.usecases.course import (
    EXPLAIN,
    EXPLAINED,
    SHARED,
    Chapter,
    Course,
    chapter_outline,
    course,
    snapshot,
)
from tansaku.application.usecases.pool import Pool
from tansaku.application.usecases.roadmap import is_aside_module
from tansaku.domain import insight as D
from tansaku.domain import narration as N
from tansaku.domain.map import CodeMap, NodeKind
from tansaku.languages.python.typed_names import module_imports, typed_names

TASK_MARK = "<<材料>>"
MAX_ASKED = 40  # 1 回の上限。残りは続きで頼む
PROMPT_LIMIT = 512_000  # Codex の 1 ターンの上限。Claude も同じ分け方で保存する
FUNC_LINES = 60  # 頼むときに入れる関数・クラスの本文の行
RECAP_LINES = 30  # ほかの章で説明した関数の本文の行（流れの中で一言触れるため。Issue #182）
MAX_RECAP = 12
MAX_DEFS = 12  # 1 回の頼みで添える、使うクラスの定義の上限（Issue #267）
DEF_LINES = 40  # 定義の本文の行  # 1 章で本文を添える、ほかの章で説明した関数の上限
README_LINES = 150
MAX_ENTRIES = 60
MAX_CLASSES = 20
MAX_TURNS = 4
# 同時に頼む数は Pool が決める（仕事の数だけ。上限に当たったら絞る。Issue #268）
RETRIES = 1
_READMES = ("README.md", "README.rst", "README.txt", "README")

Reader = Callable[[str], str]


def _key(repo: str, name: str) -> str:
    return f"{repo}\0{name}"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _lines(
    read: Reader | None, path: str, start: int, end: int, limit: int = FUNC_LINES
) -> str | None:
    if read is None:
        return None
    try:
        text = read(path)
    except (OSError, KeyError):
        return None
    lines = text.splitlines()[start - 1 : min(end, start - 1 + limit)]
    return "\n".join(f"{start + i}|{t}" for i, t in enumerate(lines))


def _readme(read: Reader | None) -> str | None:
    if read is None:
        return None
    for name in _READMES:
        try:
            return "\n".join(read(name).splitlines()[:README_LINES])
        except (OSError, KeyError):
            continue
    return None


def _rows(
    chapter: Chapter, read: Reader | None, scopes: ScopeReader | None
) -> list[dict[str, Any]]:
    if read is not None and scopes is not None:
        return chapter_outline(chapter, read, scopes)
    return [asdict(s) for s in chapter.steps]


def _sources(value: Any) -> list[str]:
    if isinstance(value, dict):
        out = [v for k, v in value.items() if k in ("source", "readme") and isinstance(v, str)]
        for k, v in value.items():
            if k not in ("source", "readme"):
                out += _sources(v)
        return out
    if isinstance(value, list):
        return [t for v in value for t in _sources(v)]
    return []


_BUILTINS = frozenset(dir(builtins))  # Python に最初から入っている名前（Issue #198）


def known_for(
    pack: dict[str, Any],
    known: set[str],
    scopes: ScopeReader | None = None,
    *,
    imports: Callable[[str], dict[str, str]] | None = None,
) -> N.Known:
    """文に書いてよい名前：地図の名前・Python の組み込みの名前と、この頼みで渡したソース・README に出てくるもの。"""
    base = known | _BUILTINS
    defined = {
        item["id"]
        for key in ("classes", "definitions")
        for item in pack.get(key, [])
        if "id" in item and item.get("via") != "alias"
    }
    for key in ("steps", "classes", "definitions"):
        for item in pack.get(key, []):
            source = item.get("source")
            if isinstance(source, str):
                bindings = imports(item["id"]) if imports and "id" in item else {}
                base.update(typed_names(_LINE_NO.sub("", source), bindings, defined))
    sources = _sources(pack)
    names = N.Known(base, "\n".join(sources))
    masked: dict[str, str] = {}
    if scopes is not None:
        for item in pack.get("steps", []):
            source = item.get("source")
            if not source:
                continue
            plain = _LINE_NO.sub("", source)
            if re.search(r"\b_\b", plain) and scopes.binds_local(plain, "_"):
                names.underscore_steps.add(item["step"])
            if "." in plain and ('"' in plain or "'" in plain):
                files, masked[source] = scopes.constant_filenames(plain)
                names.filenames_by_step[item["step"]] = files
            if "headers" in plain or "Headers" in plain:
                keys, masked[source] = scopes.http_headers(masked.get(source, plain))
                names.headers_by_step[item["step"]] = {key.lower() for key in keys}
    if masked:
        names.name_blob = "\n".join(masked.get(text, text) for text in sources)
    return names


def shared_first(c: Course) -> dict[str, str]:
    """共通の部品が初めて出てくる機能の章（関数 → 章）。その章で説明を頼む（Issue #194）。"""
    out: dict[str, str] = {}
    for ch in c.chapters:
        if ch.kind != "feature":
            continue
        for s in ch.steps:
            if s.status == SHARED and s.kind == NodeKind.FUNCTION.value:
                out.setdefault(s.node_id, ch.id)
    return out


def chapter_pack(
    chapter: Chapter,
    read: Reader | None,
    scopes: ScopeReader | None,
    part_name: str = "",
    *,
    course_: Course | None = None,
    code_map: CodeMap | None = None,
) -> dict[str, Any]:
    """機能の章を頼むときの情報。並びは決まっている。read が無ければ本文は入れない。

    course_ を渡すと、共通の部品が初めて出てくる章では、その説明も頼む。
    code_map を渡すと、関数が使うクラスの定義も添える（Issue #267）。
    """
    return chapter_parts(chapter, read, scopes, part_name, course_=course_, code_map=code_map)[0]


def chapter_parts(
    chapter: Chapter,
    read: Reader | None,
    scopes: ScopeReader | None,
    part_name: str = "",
    *,
    course_: Course | None = None,
    code_map: CodeMap | None = None,
    roles: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """章とその続き。1 回の対象数と送信量の両方で分ける（ADR 0062・0076）。"""
    rows = _rows(chapter, read, scopes)
    first = shared_first(course_) if course_ is not None else {}
    seen: set[str] = set()

    def wanted(r: dict[str, Any]) -> bool:
        if r["status"] == EXPLAIN:
            return True
        if r["status"] == SHARED and first.get(r["node_id"]) == chapter.id:
            if r["node_id"] in seen:
                return False
            seen.add(r["node_id"])
            return True
        return False

    every = [r["order"] for r in rows if wanted(r)]
    guard_rows = {r["order"]: r for r in rows if r["depth"] == 1 and r.get("edge") == "depends"}
    guards = [r["node_id"] for r in guard_rows.values()]
    explained = sum(1 for r in rows if r["status"] == EXPLAIN)
    out: list[dict[str, Any]] = []
    outline: dict[str, Any] = {}

    def add(asked: list[int]) -> None:
        head = not out
        pack: dict[str, Any]
        if head:
            pack = {
                "kind": "chapter",
                "feature": part_name,
                "chapter": chapter.title,
                "entry": chapter.entry,
                "entries": list(chapter.entries),
                "guards": guards,
                "asked": asked,
                "asked_omitted": max(0, explained - len(asked)),
            }
        else:
            pack = {
                "kind": "chapter_more",
                "chapter": chapter.title,
                "entry": chapter.entry,
                "part": len(out) + 1,
                "asked": asked,
            }
        steps = _items(rows, asked, read, recap=head)
        pack["steps"] = steps
        _add_definitions(pack, rows, asked, read, code_map)
        if head and roles and code_map is not None:
            pack["modules"] = _modules(rows, roles, code_map)
        rules = _chapter_rules(head)
        if not asked or _fits(rules, pack):
            out.append(pack)
            return

        if not outline:
            outline.update(chapter_context.outline(rows))
        pack.update(outline)
        pack["guards"] = guards
        pack["steps"] = chapter_context.details(steps, asked, set(guard_rows))
        if head:
            pack["outcomes"] = [[st["step"], st["exits"]] for st in steps if st.get("exits")]
        # 入口の依存の中身を、説明対象の外でも既存の抜粋枠内で優先する。
        picked = set(asked)
        remaining = MAX_RECAP
        for st in pack["steps"]:
            if st["step"] in picked:
                continue
            st.pop("source", None)
            if st["step"] in guard_rows and remaining:
                r = guard_rows[st["step"]]
                src = _lines(read, r["file"], r["line"], r["line_end"], RECAP_LINES)
                if src is not None:
                    st["source"] = src
                    remaining -= 1
        if _fits(rules, pack):
            out.append(pack)
            return
        smaller = chapter_context.share_prefixes(outline)
        if smaller is not outline:
            pack.update(smaller)
            if _fits(rules, pack):
                out.append(pack)
                return
        pack.pop("outcomes", None)
        if not _fits(rules, pack):
            pack["steps"] = [
                st for st in pack["steps"] if st["step"] in picked or st["step"] in guard_rows
            ]
        # 全件の経路だけで超えるなら、分割を繰り返さず _ask で送信前に知らせる。
        if (
            len(asked) > 1
            and not _fits(rules, pack)
            and _fits(rules, {"kind": pack["kind"], **smaller})
        ):
            mid = len(asked) // 2
            add(asked[:mid])
            add(asked[mid:])
            return
        out.append(pack)

    for start in range(0, max(1, len(every)), MAX_ASKED):
        add(every[start : start + MAX_ASKED])
    return out


MAX_MODULES = 12  # 章の材料に入れる、通るモジュールの役目の上限


def _modules(
    rows: list[dict[str, Any]], roles: dict[str, str], code_map: CodeMap
) -> list[dict[str, str]]:
    """章が通るモジュールの役目（第 1 段の結果。出てくる順。Issue #268）。"""
    by_id = {n.id: n for n in code_map.nodes}
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for r in rows:
        if r["node_id"] not in by_id:
            continue
        mod = architecture.module_of(r["node_id"], by_id)
        if mod in seen or mod not in roles:
            continue
        seen.add(mod)
        out.append({"id": mod, "role": roles[mod]})
    return out[:MAX_MODULES]


def _add_definitions(
    pack: dict[str, Any],
    rows: list[dict[str, Any]],
    asked: list[int],
    read: Reader | None,
    code_map: CodeMap | None,
) -> None:
    """頼む関数が使うクラスの定義の本文を添える（Issue #267）。出てくる順に、上限まで。"""
    if read is None or code_map is None:
        return
    picked = set(asked)
    found: dict[str, str | None] = {}  # id → 別名なら文。クラスなら None（あとで本文を読む）
    via: dict[str, str] = {}  # 親クラス・別名の印（Issue #270）
    for r in rows:
        if r["order"] not in picked:
            continue
        body = _lines(read, r["file"], r["line"], r["line_end"])
        if body is None:
            continue
        plain = _LINE_NO.sub("", body)
        for aid, text in defs.used_aliases(code_map, r["node_id"], plain, read):
            found.setdefault(aid, text)
            via.setdefault(aid, "alias")
        for cid in defs.used_classes(code_map, r["node_id"], plain):
            if cid in found:
                continue
            found[cid] = None
            for base in defs.bases_of(code_map, cid, read):
                if base not in found:
                    found[base] = None
                    via[base] = "base"
    ids = list(found)
    items = []
    for did in ids[:MAX_DEFS]:
        shown = found[did]
        if shown is None:
            span = defs.class_span(code_map, did)
            shown = _lines(read, *span, DEF_LINES) if span is not None else None
        if shown is not None:
            item = {"id": did, "source": shown}
            if did in via:
                item["via"] = via[did]
            items.append(item)
    pack["definitions"] = items
    if len(ids) > MAX_DEFS:
        pack["definitions_omitted"] = len(ids) - MAX_DEFS


def _items(
    rows: list[dict[str, Any]], asked: list[int], read: Reader | None, *, recap: bool
) -> list[dict[str, Any]]:
    """頼むステップの並び。asked の関数には本文を添える。"""
    picked = set(asked)
    n_recap = 0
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
        if r["status"] == EXPLAIN or r["order"] in picked:
            item["exits"] = [x["text"] for x in r.get("exits", [])]
            item["branches"] = [b["label"] for b in r.get("blocks", [])]
            item["outside"] = [o["raw"] for o in r.get("outside", [])][:12]
            src = (
                _lines(read, r["file"], r["line"], r["line_end"]) if r["order"] in picked else None
            )
            if src is not None:
                item["source"] = src
        elif r["status"] in (EXPLAINED, SHARED):
            # ほかの章で説明した関数も、何をするかが分かるように中身を添える（文は頼まない）
            item["explained_in"] = r["ref"]
            item["exits"] = [x["text"] for x in r.get("exits", [])]
            if recap and n_recap < MAX_RECAP:
                src = _lines(read, r["file"], r["line"], r["line_end"], RECAP_LINES)
                if src is not None:
                    item["source"] = src
                    n_recap += 1
        steps.append(item)
    return steps


def book_pack(
    code_map: CodeMap, c: Course, read: Reader | None, feature_names: dict[str, str]
) -> dict[str, Any]:
    """本の前半を頼むときの情報。"""
    by_id = {n.id: n for n in code_map.nodes}
    entry_part = {e: ch.part for ch in c.chapters for e in ch.entries}
    for part in c.parts:
        for same in part.same_shape:
            entry_part[same] = part.id
    entries: list[dict[str, Any]] = []
    for ep in sorted(code_map.entry_points, key=lambda x: (x.framework, x.path or "", x.node_id)):
        if ep.node_id not in entry_part:
            continue
        entries.append(
            {
                "id": ep.node_id,
                "framework": ep.framework,
                "kind": ep.kind,
                "method": ep.method,
                "path": ep.path,
                "feature": entry_part[ep.node_id],
            }
        )
    data = c.chapter("data")
    classes = [i.node_id for i in data.items]
    for n in code_map.nodes:
        if len(classes) >= MAX_CLASSES:
            break
        if n.kind is NodeKind.CLASS and n.id not in classes:
            mod = architecture.module_of(n.id, by_id)
            if not is_aside_module(mod, by_id[mod].path if mod in by_id else ""):
                classes.append(n.id)
    pack: dict[str, Any] = {
        "kind": "book",
        "features": [
            {
                "id": p.id,
                "name": feature_names.get(p.id, p.name),
                "entries": len(p.chapters) + len(p.same_shape),
            }
            for p in c.parts
        ],
        "entries": entries[:MAX_ENTRIES],
        "layers": [
            {"layer": i.node_id, "title": i.label, "modules": i.members[:20]}
            for i in c.chapter("architecture").items
        ],
        "classes": [],
        "shared": [i.node_id for i in c.chapter("shared").items][:20],
    }
    for cid in classes:
        n = by_id[cid]
        item: dict[str, Any] = {"id": cid, "file": n.path}
        src = _lines(read, n.path, n.line_start, n.line_end)
        if src is not None:
            item["source"] = src
        pack["classes"].append(item)
    readme = _readme(read)
    if readme is not None:
        pack["readme"] = readme
    return pack


# 今のバージョンの指紋 → 前のバージョンの指紋（新しい順。Issue #259）
_OLDER: dict[str, tuple[str, ...]] = {}


# 今の指紋 → 同じバージョンで、行番号を入れて作っていた前の指紋（Issue #265）
_LEGACY: dict[str, str] = {}
_LINE_NO = re.compile(r"(?m)^\d+\|")


def _no_line_numbers(value: Any) -> Any:
    """ソースの行番号（`12|`）を外す。上に行が足されてずれただけなら、同じ中身とみなす。"""
    if isinstance(value, dict):
        return {
            k: _LINE_NO.sub("", v) if k == "source" and isinstance(v, str) else _no_line_numbers(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_no_line_numbers(v) for v in value]
    return value


def _digest_for(
    pack: dict[str, Any], sent: bool, version: str, *, line_numbers: bool = True
) -> str:
    # 機能の名前（AI が後から付け直すもの）は指紋に入れない。名前が変わっても章の文は使い回す
    # モジュールの役目（第 1 段の文。Issue #268）も入れない。役目の文が書き直されても、章は作り直さない
    stable = {k: v for k, v in pack.items() if k not in ("feature", "modules")}
    if _version_no(version) == 10 and "definitions" in stable:
        # 親クラス・型の別名（Issue #270）は narrator-11 から
        stable["definitions"] = [d for d in stable["definitions"] if "via" not in d]
    if _version_no(version) < 10:
        # 使う定義（Issue #267）は narrator-10 から。前のバージョンの指紋は前の材料のまま
        stable.pop("definitions", None)
        stable.pop("definitions_omitted", None)
    if not line_numbers:
        stable = _no_line_numbers(stable)
    if "features" in stable:
        stable["features"] = [
            {k: v for k, v in f.items() if k != "name"} for f in stable["features"]
        ]
    if "steps" in stable and _version_no(version) >= N.STABLE_DIGEST_FROM:
        # 章の id は章の並びの番号。並びを変えても文を使い回すため、指紋に入れない（Issue #261）
        stable["steps"] = [
            {k: v for k, v in st.items() if k != "explained_in"} for st in stable["steps"]
        ]
    body = json.dumps(stable, ensure_ascii=False, sort_keys=True)
    return D.digest_of([version, "src" if sent else "map-only", _sha(body)])


def _version_no(version: str) -> int:
    tail = version.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _digest(pack: dict[str, Any], sent: bool) -> str:
    now = _digest_for(pack, sent, N.NARRATOR_VERSION, line_numbers=False)
    if now not in _LEGACY:
        _LEGACY[now] = _digest_for(pack, sent, N.NARRATOR_VERSION)
    if now not in _OLDER:
        _OLDER[now] = tuple(_digest_for(pack, sent, v) for v in N.SHOWN_WHILE_REWRITING)
    return now


def _get(store: InsightStore, kind: str, key: str, digest: str) -> dict[str, Any] | None:
    """今のバージョンで書いた文。無ければ作り直す。

    行番号を入れて作っていた前の指紋で残っていても、今のバージョンの文なので使う（Issue #265）。
    """
    got = store.get(kind, key, digest)
    if got is None and digest in _LEGACY:
        got = store.get(kind, key, _LEGACY[digest])
    return got


def _reusable(
    store: InsightStore, kind: str, key: str, digest: str, asked: Sequence[int]
) -> dict[str, Any] | None:
    """完了数と再開に共通の判定。旧版で保存した空のパートも表示用には残す。"""
    got = _get(store, kind, key, digest)
    if got is not None and asked and not N.has_explanation(got, asked):
        return None
    return got


def _keep(
    store: InsightStore, kind: str, key: str, digest: str, asked: Sequence[int]
) -> dict[str, Any] | None:
    """再利用できる文を前の指紋で見つけたら、新しい指紋で残し直す。"""
    got = _reusable(store, kind, key, digest, asked)
    if got is not None and store.get(kind, key, digest) is None:
        store.put(kind, key, digest, got)
    return got


def _shown(store: InsightStore, kind: str, key: str, digest: str) -> dict[str, Any] | None:
    """画面に出す文。作り直しが終わるまでは、前に書いた文を出す（Issue #259・#274）。"""
    got = _get(store, kind, key, digest)
    for old in _OLDER.get(digest, ()):
        if got is not None:
            break
        got = store.get(kind, key, old)
    # 渡す材料も変わって前の指紋が作れないときも、その章の最後の文を出す（Issue #274）
    return got if got is not None else store.latest(kind, key)


def _chapter_rules(head: bool) -> str:
    return (P.CHAPTER_RULES if head else P.MORE_RULES) + "\n\n" + P.EXAMPLE_STEP


def _stable_task(task: dict[str, Any]) -> dict[str, Any]:
    # 読出し時に無い機能名・役目で分割位置が変わると、保存した続きを引けない。
    if task["kind"] != "chapter":
        return task
    return {k: ("" if k == "feature" else v) for k, v in task.items() if k != "modules"}


def _fits(rules: str, task: dict[str, Any]) -> bool:
    # 通常の章は従来のまま。巨大な章は指摘を書き込む余地を残す。
    reserve = 2048 if "outline" in task else 0
    return len(_prompt(rules, _stable_task(task), []).encode()) <= PROMPT_LIMIT - reserve


def _prompt(rules: str, task: dict[str, Any], problems: list[str]) -> str:
    compact = "outline" in task
    if compact:
        rules += "\n\n" + chapter_context.GUIDE
        if "prefixes" in task:
            rules += "\nids の [i, 名前] は prefixes[i] に名前をつないだ完全修飾名です。"
    note = ""
    if problems:
        note = (
            "前の答えには次の問題がありました。直して、もう一度すべて書いてください：\n"
            + "\n".join(f"- {p}" for p in problems[:30])
            + "\n\n"
        )

    def material(data: dict[str, Any]) -> str:
        body = (
            json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if compact
            else json.dumps(data, ensure_ascii=False, indent=1)
        )
        return TASK_MARK + "\n" + body

    prefix = rules + "\n\n"
    tail = material(task)
    prompt = prefix + note + tail
    if task.get("kind") not in ("chapter", "chapter_more") or len(prompt.encode()) <= PROMPT_LIMIT:
        return prompt
    if task.get("feature") or "modules" in task:
        tail = material(_stable_task(task))
    if not problems:
        return prefix + tail

    # 確定済みの番号・本文を維持するため、まずインデントを省き、長い指摘だけを縮める。
    if not compact:
        compact = True
        tail = material(_stable_task(task))
    room = PROMPT_LIMIT - len((prefix + tail).encode()) - 2
    if len(note.encode()) > room + 2:
        note = "修正：" + "、".join(problems[:30])
        note = note.encode()[: max(0, room)].decode(errors="ignore") + "\n\n"
    return prefix + note + tail


async def _ask(
    pool: Pool,
    model: AgentModel,
    env: dict[str, str],
    rules: str,
    task: dict[str, Any],
    schema: dict[str, Any],
    check: Callable[[Any, bool], N.Checked],
) -> tuple[N.Checked, int]:
    problems: list[str] = []
    got = N.Checked()
    retried = 0
    for attempt in range(RETRIES + 1):
        if attempt:
            retried += 1
        prompt = _prompt(rules, task, problems)
        if task.get("kind") in ("chapter", "chapter_more") and len(prompt.encode()) > PROMPT_LIMIT:
            raise LlmFailed(
                "章の解説に必要な情報が分割後も送信サイズの上限（512,000 バイト）を超えるため、送信できませんでした。",
                code=GenerationError.INPUT_TOO_LARGE,
            )
        async with pool.sending():
            raw = await model.run(
                system=P.SYSTEM,
                prompt=prompt,
                tools=[],
                env=env,
                schema=schema,
                max_turns=MAX_TURNS,
            )
        got = check(raw, attempt == RETRIES)
        if not got.problems:
            break
        problems = got.problems
    return got, retried


def _more_key(repo: str, entry: str, part: int) -> str:
    return _key(repo, f"chapter:{entry}#{part}")


@dataclass
class _ChapterProgress:
    id: str
    title: str
    done: int
    total: int


def _labeler(pack: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    """残す章の解説に、章の題と各ステップの関数を添える（表として読むため。Issue #208）。"""
    ids = {item["step"]: item["id"] for item in pack["steps"]}

    def label(payload: dict[str, Any]) -> None:
        payload["title"] = pack["chapter"]
        for st in payload.get("steps", []):
            st["node_id"] = ids.get(st.get("step"))

    return label


async def narrate(
    code_map: CodeMap,
    model: AgentModel,
    store: InsightStore,
    env: dict[str, str],
    *,
    repo: str,
    read: Reader | None,
    scopes: ScopeReader | None,
    feature_names: dict[str, str] | None = None,
    on_chapter: Callable[[int, int], None] | None = None,
    on_parts: Callable[[int, int, list[dict[str, Any]]], None] | None = None,
    counted: Callable[[bool], None] | None = None,
    on_plan: Callable[[dict[str, int]], None] | None = None,
    pool: Pool | None = None,
    roles: dict[str, str] | None = None,
) -> dict[str, int]:
    """本の前半と機能の章の文を作って残す。read が None ならソースの本文は送らない。"""
    c = course(code_map)
    names = feature_names or {}
    chapters = [ch for ch in c.chapters if ch.kind == "feature"]
    known = D.known_names(code_map)
    paths = {n.id: n.path for n in code_map.nodes}

    @lru_cache(maxsize=128)
    def file_imports(path: str) -> dict[str, str]:
        if read is None:
            return {}
        try:
            return module_imports(read(path))
        except (OSError, KeyError):
            return {}

    def imports(node: str) -> dict[str, str]:
        return file_imports(paths[node]) if node in paths else {}

    total = len(chapters) + 1

    stats = {"asked": 0, "reused": 0, "retried": 0}
    plan = {"reused": 0, "rewrite": 0, "new": 0}  # 頼む前の内訳（Issue #204）

    def planned(kind: str, key: str) -> None:
        plan["rewrite" if store.has(kind, key) else "new"] += 1

    finished = 0
    pool = pool or Pool()

    def done() -> None:
        nonlocal finished
        finished += 1
        if on_chapter is not None:
            on_chapter(finished, total)
        publish()

    active: dict[str, _ChapterProgress] = {}

    def publish() -> None:
        if on_parts is not None:
            on_parts(finished, total, [asdict(row) for row in active.values()])

    async def finish(tasks: list[Coroutine[Any, Any, None]], chapter: _ChapterProgress) -> None:
        try:
            results = await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            if active.pop(chapter.id, None) is not None:
                publish()
        for result in results:
            if isinstance(result, BaseException):
                raise result

    async def ask(
        kind: str,
        key: str,
        digest: str,
        rules: str,
        task: dict[str, Any],
        schema: dict[str, Any],
        check: Callable[[Any, bool], N.Checked],
        label: Callable[[dict[str, Any]], None] | None = None,
        chapter: _ChapterProgress | None = None,
    ) -> None:
        async def send() -> tuple[N.Checked, int]:
            # Pool で順番を待つ章はまだ表示しない。再試行でも同じ章を使う。
            if chapter is not None and chapter.id not in active:
                active[chapter.id] = chapter
                publish()
            return await _ask(pool, model, env, rules, task, schema, check)

        got, again = await pool.run(send)
        stats["retried"] += again
        stats["asked"] += 1
        if got.value is None:
            return
        payload = N.to_json(got)
        if label is not None:
            label(payload)
        store.put(kind, key, digest, payload)
        if counted:
            counted(False)
        # パートごとに 1 つの仕事。再試行を終えて保存できたときだけ数える。
        if chapter is None:  # 本の前半
            done()
            return
        chapter.done += 1
        if chapter.done == chapter.total:
            del active[chapter.id]
            done()
        else:
            publish()

    jobs: list[Coroutine[Any, Any, None]] = []
    book = book_pack(code_map, c, read, names)
    digest = _digest(book, read is not None)
    if _keep(store, "book", _key(repo, "book"), digest, ()) is not None:
        if counted:
            counted(True)
        stats["reused"] += 1
        plan["reused"] += 1
        done()
    else:
        planned("book", _key(repo, "book"))
        entries = {e["id"] for e in book["entries"]}
        classes = {x["id"] for x in book["classes"]}
        book_known = known_for(book, known, imports=imports)
        jobs.append(
            ask(
                "book",
                _key(repo, "book"),
                digest,
                P.BOOK_RULES,
                book,
                P.book_schema(),
                lambda raw, final: N.check_book(raw, entries, classes, book_known, final=final),
            )
        )

    parts = {p.id: names.get(p.id, p.name) for p in c.parts}
    keep_more: set[str] = set()
    for ch in chapters:
        assert ch.entry is not None
        packs = chapter_parts(
            ch,
            read,
            scopes,
            parts.get(ch.part or "", ""),
            course_=c,
            code_map=code_map,
            roles=roles,
        )
        pack = packs[0]
        digest = _digest(pack, read is not None)
        key = _key(repo, f"chapter:{ch.entry}")
        kept = _keep(store, "chapter", key, digest, pack["asked"])
        if kept is not None and counted:
            counted(True)
        if kept is not None and "title" not in kept:
            # 前のバージョンで残した解説には、題と関数を足しておく（Issue #208）
            _labeler(pack)(kept)
            store.put("chapter", key, digest, kept)
        progress = _ChapterProgress(ch.id, ch.title, 0, len(packs))
        todo: list[Coroutine[Any, Any, None]] = []
        if kept is None and pack["asked"]:
            want = pack["asked"]
            k = known_for(pack, known, scopes, imports=imports)
            todo.append(
                ask(
                    "chapter",
                    key,
                    digest,
                    _chapter_rules(True),
                    pack,
                    P.chapter_schema(),
                    lambda raw, final, want=want, k=k: N.check_chapter(  # type: ignore[misc]
                        raw, want, k, final=final
                    ),
                    _labeler(pack),
                    progress,
                )
            )
        # 長い章の続き。全部そろって、できた章になる（Issue #261）
        for more in packs[1:]:
            more_key = _more_key(repo, ch.entry, more["part"])
            keep_more.add(more_key)
            more_digest = _digest(more, read is not None)
            if _keep(store, "chapter_more", more_key, more_digest, more["asked"]) is not None:
                if counted:
                    counted(True)
                continue
            want = more["asked"]
            k = known_for(more, known, scopes, imports=imports)
            todo.append(
                ask(
                    "chapter_more",
                    more_key,
                    more_digest,
                    _chapter_rules(False),
                    more,
                    P.more_schema(),
                    lambda raw, final, want=want, k=k: N.check_more(  # type: ignore[misc]
                        raw, want, k, final=final
                    ),
                    _labeler(more),
                    progress,
                )
            )
        if not todo:
            if kept is not None:
                stats["reused"] += 1
                plan["reused"] += 1
            done()
            continue
        planned("chapter", key)
        progress.done = len(packs) - len(todo)  # 今の指紋で再利用できる分
        jobs.append(finish(todo, progress))
    # 今の教科書に無い章（章の分け方を変える前のものなど）の解説は消す（Issue #210）
    store.prune("chapter", repo, {_key(repo, f"chapter:{ch.entry}") for ch in chapters})
    store.prune("chapter_more", repo, keep_more)
    if on_plan is not None:
        on_plan(dict(plan))
    # 一斉に頼む。1 つが落ちても、ほかの章は作り終えて残す。落ちたものは最後に知らせる
    results = await asyncio.gather(*jobs, return_exceptions=True)
    for r in results:
        if isinstance(r, BaseException):
            raise r
    asked, reused, retried = stats["asked"], stats["reused"], stats["retried"]
    return {
        "chapters": len(chapters),
        "asked": asked,
        "reused": reused,
        "retried": retried,
        "rewrite": plan["rewrite"],
        "new": plan["new"],
    }


def written(
    code_map: CodeMap,
    store: InsightStore,
    *,
    repo: str,
    read: Reader | None,
    scopes: ScopeReader | None = None,
) -> dict[str, int]:
    """今の中身に合う文が残っている数（本の前半 1 と機能の章）。頼むものが無い章はできた数に入れる。

    章を開くたびに呼ばれるので、地図ごとに「何をどの指紋で探すか」を覚えておく（Issue #218）。
    地図はソースを読み直すたびに作り直すので、同じ地図なら中身も同じ。
    """
    wanted = _wanted(code_map, repo, read, scopes)
    done = sum(1 for parts in wanted if all(_reusable(store, *part) is not None for part in parts))
    return {"done": done, "total": len(wanted)}


_WANTED_MAX = 8
# 1 つが本の前半か機能の章 1 つ。中は（種類, 鍵, 指紋, 対象の番号）で、全部そろえばできた数に入れる。
# 長い章は続きも入る（Issue #261）。頼むものが無い章は空
_Wanted = list[list[tuple[str, str, str, tuple[int, ...]]]]
_wanted_seen: OrderedDict[
    tuple[int, int, str, bool], tuple[CodeMap, object, tuple[Any, ...], _Wanted]
]
_wanted_seen = OrderedDict()
_wanted_lock = threading.Lock()


def _wanted(
    code_map: CodeMap, repo: str, read: Reader | None, scopes: ScopeReader | None
) -> _Wanted:
    """数える物ごとの（種類, 鍵, 指紋, 対象の番号）の並び。"""
    # 関数の中を読む役の有る無しで、章に添えるもの（出口など）が変わるので鍵に入れる
    mark = (id(code_map), id(scopes), repo, read is not None)
    snap = snapshot(code_map)
    with _wanted_lock:
        hit = _wanted_seen.get(mark)
        if hit is not None and hit[0] is code_map and hit[1] is scopes and hit[2] == snap:
            _wanted_seen.move_to_end(mark)
            return hit[3]
    c = course(code_map)
    sent = read is not None
    out: _Wanted = [
        [("book", _key(repo, "book"), _digest(book_pack(code_map, c, read, {}), sent), ())]
    ]
    for ch in c.chapters:
        if ch.kind != "feature":
            continue
        assert ch.entry is not None
        packs = chapter_parts(ch, read, scopes, course_=c, code_map=code_map)
        if not packs[0]["asked"]:
            out.append([])
            continue
        mine = [
            (
                "chapter",
                _key(repo, f"chapter:{ch.entry}"),
                _digest(packs[0], sent),
                tuple(packs[0]["asked"]),
            )
        ]
        mine += [
            (
                "chapter_more",
                _more_key(repo, ch.entry, m["part"]),
                _digest(m, sent),
                tuple(m["asked"]),
            )
            for m in packs[1:]
        ]
        out.append(mine)
    with _wanted_lock:
        _wanted_seen[mark] = (code_map, scopes, snap, out)
        while len(_wanted_seen) > _WANTED_MAX:
            _wanted_seen.popitem(last=False)
    return out


_BOOK_PARTS = {
    "intro": ("product", "use_cases", "glossary", "stack"),
    "architecture": ("design",),
    "data": ("data",),
}


def _first_sentence(text: str) -> str:
    head, sep, _ = text.partition("。")
    return head + sep


def _saved_steps(
    chapter: Chapter,
    store: InsightStore,
    repo: str,
    src: Reader | None,
    scopes: ScopeReader | None,
    c: Course,
    code_map: CodeMap | None = None,
) -> dict[str, Any] | None:
    """画面に出す章の文。長い章は、残っている続きのステップの文も合わせる（Issue #261）。"""
    assert chapter.entry is not None
    packs = chapter_parts(chapter, src, scopes, course_=c, code_map=code_map)
    sent = src is not None
    saved = _shown(
        store, "chapter", _key(repo, f"chapter:{chapter.entry}"), _digest(packs[0], sent)
    )
    if not saved:
        return None
    # _shown は作り直し中に以前の文も返す。分割位置が変わっても番号を重ねない。
    nodes = {s.order: s.node_id for s in chapter.steps}

    def matching(part: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
        wanted = set(part["asked"])
        return [
            s
            for s in payload.get("steps", [])
            if s["step"] in wanted and s.get("node_id", nodes[s["step"]]) == nodes[s["step"]]
        ]

    steps = matching(packs[0], saved)
    # 先頭は章の導入なども表示する。続きは本文を採用したパートだけを数える。
    unverified = list(saved.get("unverified", []))
    for more in packs[1:]:
        got = _shown(
            store, "chapter_more", _more_key(repo, chapter.entry, more["part"]), _digest(more, sent)
        )
        if got and (matched := matching(more, got)):
            steps.extend(matched)
            unverified.extend(got.get("unverified", []))
    return {**saved, "steps": steps, "unverified": list(dict.fromkeys(unverified))}


def _recaps(
    chapter: Chapter,
    store: InsightStore,
    repo: str,
    src: Reader | None,
    scopes: ScopeReader | None,
    c: Course,
    code_map: CodeMap | None = None,
) -> dict[int, str]:
    """ほかの章で説明したステップに、その章の要点（summary）を付ける（ステップの番号 → 文）。

    共通の部品は、初めて出てくる章で説明を頼んでいる。その章の要点を使う。
    """
    first = shared_first(c)
    where: dict[int, tuple[str, str]] = {}  # ステップの番号 → （章, 関数）
    for s in chapter.steps:
        if s.status == EXPLAINED and s.ref:
            where[s.order] = (s.ref, s.node_id)
        elif s.status == SHARED and first.get(s.node_id) not in (None, chapter.id):
            where[s.order] = (first[s.node_id], s.node_id)
    if not where:
        return {}
    by_id = {x.id: x for x in c.chapters}
    texts: dict[str, dict[str, str]] = {}  # 章 → 関数 → その章の要点

    def summary_in(chapter_id: str) -> dict[str, str]:
        if chapter_id not in texts:
            ref = by_id.get(chapter_id)
            texts[chapter_id] = {}
            if ref is None or ref.entry is None:
                return texts[chapter_id]
            saved = _saved_steps(ref, store, repo, src, scopes, c, code_map)
            if saved:
                node_of = {x.order: x.node_id for x in ref.steps}
                for t in saved.get("steps", []):
                    text = t.get("summary") or _first_sentence(t.get("what") or "")
                    if t["step"] in node_of and text:
                        texts[chapter_id].setdefault(node_of[t["step"]], text)
        return texts[chapter_id]

    out: dict[int, str] = {}
    for order, (cid, node) in where.items():
        text = summary_in(cid).get(node)
        if text:
            out[order] = text
    return out


def attach(
    view: dict[str, Any],
    chapter: Chapter,
    store: InsightStore,
    *,
    repo: str,
    read: Reader,
    scopes: ScopeReader | None = None,
    code_map: CodeMap | None = None,
    feature_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """章の見た目（course_chapter_view の形）に、残っている AI の文（ai）を付ける。中身が変わっていたら付けない。"""
    consent = store.consent(repo)
    if consent is None:
        return view
    src = read if consent else None
    if chapter.kind in _BOOK_PARTS:
        if code_map is None:
            return view
        c = course(code_map)
        saved = _shown(
            store,
            "book",
            _key(repo, "book"),
            _digest(book_pack(code_map, c, src, feature_names or {}), src is not None),
        )
        if not saved:
            return view
        ai: dict[str, Any] = {k: saved.get(k) for k in _BOOK_PARTS[chapter.kind]}
        if "use_cases" in ai:
            by_entry = {e: ch.id for ch in c.chapters for e in ch.entries}
            same = {e: p.chapters[0] for p in c.parts for e in p.same_shape if p.chapters}
            ai["use_cases"] = [
                {**u, "chapter": by_entry.get(u["entry"]) or same.get(u["entry"])}
                for u in ai["use_cases"] or []
            ]
        return {**view, "ai": {**ai, "unverified": saved.get("unverified", []), "origin": "llm"}}
    if chapter.entry is None or code_map is None:
        return view
    c = course(code_map)
    saved = _saved_steps(chapter, store, repo, src, scopes, c, code_map)
    if not saved:
        return view
    texts = {s["step"]: s for s in saved.get("steps", [])}
    recaps = _recaps(chapter, store, repo, src, scopes, c, code_map)
    steps = []
    for s in view["steps"]:
        t = texts.get(s["order"])
        if t:
            steps.append({**s, "ai": {k: t[k] for k in ("what", "why", "tip")}})
        elif s["order"] in recaps:
            steps.append({**s, "ai": {"recap": recaps[s["order"]]}})
        else:
            steps.append(s)
    ai = {
        k: saved.get(k)
        for k in ("intro", "access", "prerequisites", "flow", "pitfalls", "questions")
    }
    return {
        **view,
        "steps": steps,
        "ai": {**ai, "unverified": saved.get("unverified", []), "origin": "llm"},
    }

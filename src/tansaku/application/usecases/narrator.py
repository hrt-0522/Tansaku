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
from tansaku.application.usecases import (
    architecture,
    chapter_input,
    effects,
    incremental,
    route_access,
    source_tool,
)
from tansaku.application.usecases import narrator_prompt as P
from tansaku.application.usecases.course import (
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
from tansaku.application.usecases.source_tool import LINE_NO, Reader, read_readme, source_lines
from tansaku.domain import insight as D
from tansaku.domain import narration as N
from tansaku.domain.map import CodeMap, NodeKind
from tansaku.languages.python.typed_names import module_imports, typed_names

# 既存の呼び出し元が参照する上限と材料の区切り。
FUNC_LINES = source_tool.FUNC_LINES
RECAP_LINES = chapter_input.RECAP_LINES
MAX_RECAP = chapter_input.MAX_RECAP
MAX_MODULES = chapter_input.MAX_MODULES
MAX_DEFS = chapter_input.MAX_DEFS
DEF_LINES = chapter_input.DEF_LINES
PROMPT_LIMIT = P.PROMPT_LIMIT
TASK_MARK = P.TASK_MARK
shared_first = chapter_input.shared_first
MAX_ASKED = 40  # 1 回の上限。残りは続きで頼む
README_LINES = 150
MAX_ENTRIES = 60
MAX_CLASSES = 20
MAX_TURNS = 4
# 同時に頼む数は Pool が決める（仕事の数だけ。上限に当たったら絞る。Issue #268）
RETRIES = 1


def _key(repo: str, name: str) -> str:
    return f"{repo}\0{name}"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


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
                base.update(typed_names(LINE_NO.sub("", source), bindings, defined))
    sources = _sources(pack)
    names = N.Known(base, "\n".join(sources))
    masked: dict[str, str] = {}
    if scopes is not None:
        for item in pack.get("steps", []):
            source = item.get("source")
            if not source:
                continue
            plain = LINE_NO.sub("", source)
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
    first: dict[str, str] | None = None,
    pre_access: bool = False,
) -> list[dict[str, Any]]:
    """章とその続き。1 回の対象数と送信量の両方で分ける（ADR 0062・0076）。"""
    rows = (
        chapter_outline(chapter, read, scopes)
        if read is not None and scopes is not None
        else [asdict(step) for step in chapter.steps]
    )
    if first is None:
        first = shared_first(course_) if course_ is not None else {}
    materials = chapter_input.ChapterInput(chapter, rows, read, part_name, code_map, roles)
    return materials.parts(first, MAX_ASKED, pre_access=pre_access)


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
    classes = _required_classes(c)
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
        src = source_lines(read, n.path, n.line_start, n.line_end)
        if src is not None:
            item["source"] = src
        pack["classes"].append(item)
    readme = read_readme(read, README_LINES, missing=(OSError, KeyError))
    if readme is not None:
        pack["readme"] = readme
    return pack


# 今のバージョンの指紋 → 前のバージョンの指紋（新しい順。Issue #259）
_OLDER: dict[str, tuple[str, ...]] = {}


# 今の指紋 → 同じバージョンで、行番号を入れて作っていた前の指紋（Issue #265）
_LEGACY: dict[str, str] = {}


def _no_line_numbers(value: Any) -> Any:
    """ソースの行番号（`12|`）を外す。上に行が足されてずれただけなら、同じ中身とみなす。"""
    if isinstance(value, dict):
        return {
            k: LINE_NO.sub("", v) if k == "source" and isinstance(v, str) else _no_line_numbers(v)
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
    if got is not None:
        return got
    older = _OLDER.get(digest, ())
    if isinstance(store, incremental.ChapterStore) and store.reading:
        legacy = (_LEGACY[digest],) if digest in _LEGACY else ()
        return store.previous(kind, key, digest, legacy + older)
    for old in older:
        if got := store.get(kind, key, old):
            return got
    # 渡す材料も変わって前の指紋が作れないときも、その章の最後の文を出す（Issue #274）
    return store.latest(kind, key)


async def _ask(
    pool: Pool,
    model: AgentModel,
    env: dict[str, str],
    rules: str,
    task: dict[str, Any],
    schema: dict[str, Any],
    check: Callable[[Any, bool], N.Checked],
    retries: int = RETRIES,
) -> tuple[N.Checked, int]:
    problems: list[str] = []
    got = N.Checked()
    retried = 0
    for attempt in range(retries + 1):
        if attempt:
            retried += 1
        prompt = P.prompt(rules, task, problems)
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
        got = check(raw, attempt == retries)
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
        route_access.apply(pack, payload)
        payload["title"] = pack["chapter"]
        for st in payload.get("steps", []):
            st["node_id"] = ids.get(st.get("step"))

    return label


def _required_classes(c: Course) -> list[str]:
    return [i.node_id for i in c.chapter("data").items]


def _missing_data(c: Course, book: dict[str, Any]) -> set[str]:
    return set(_required_classes(c)) - N.data_rows(book).keys()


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
    consistency: effects.Consistency | None = None,
    on_review: Callable[[], None] | None = None,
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
        label: Callable[[dict[str, Any]], None],
        chapter: _ChapterProgress,
    ) -> None:
        async def send() -> tuple[N.Checked, int]:
            # Pool で順番を待つ章はまだ表示しない。再試行でも同じ章を使う。
            if chapter.id not in active:
                active[chapter.id] = chapter
                publish()
            return await _ask(pool, model, env, rules, task, schema, check)

        got, again = await pool.run(send)
        stats["retried"] += again
        stats["asked"] += 1
        if got.value is None:
            return
        payload = N.to_json(got)
        label(payload)
        store.put(kind, key, digest, payload)
        if counted:
            counted(False)
        # パートごとに 1 つの仕事。再試行を終えて保存できたときだけ数える。
        chapter.done += 1
        if chapter.done == chapter.total:
            del active[chapter.id]
            done()
        else:
            publish()

    jobs: list[Coroutine[Any, Any, None]] = []
    book = book_pack(code_map, c, read, names)
    book_digest = _digest(book, read is not None)
    book_key = _key(repo, "book")
    saved_book = _keep(store, "book", book_key, book_digest, ())
    if saved_book is not None and not _missing_data(c, saved_book):
        if counted:
            counted(True)
        stats["reused"] += 1
        plan["reused"] += 1
        done()
    else:
        planned("book", book_key)
        entries = {e["id"] for e in book["entries"]}
        classes = {x["id"] for x in book["classes"]}
        book_known = known_for(book, known, imports=imports)

        async def write_book() -> None:
            async def send() -> None:
                nonlocal saved_book
                again = 0
                if saved_book is None:
                    got, again = await _ask(
                        pool,
                        model,
                        env,
                        P.BOOK_RULES,
                        {**book, "required_classes": _required_classes(c)},
                        P.book_schema(),
                        lambda raw, final: N.check_book(
                            raw, entries, classes, book_known, final=final
                        ),
                    )
                    stats["retried"] += again
                    if got.value is None:
                        return
                    saved_book = N.to_json(got)
                    store.put("book", book_key, book_digest, saved_book)
                missing = _missing_data(c, saved_book)
                if not missing or again >= RETRIES:
                    return
                # 初回が済んだら、その結果を先に残す。通信エラーからの再開も不足分だけ。
                task = {
                    "kind": "book_data",
                    "classes": [x for x in book["classes"] if x["id"] in missing],
                }
                extra, _ = await _ask(
                    pool,
                    model,
                    env,
                    P.DATA_RULES,
                    task,
                    N.schema(N.DATA_SPEC),
                    lambda raw, final: N.check_data(raw, missing, book_known),
                    retries=0,
                )
                stats["retried"] += 1
                rows = N.data_rows(saved_book)
                added = N.data_rows(extra.value or {})
                if added:
                    saved_book["data"] = list((rows | added).values())
                    saved_book["unverified"] = sorted(
                        set(saved_book.get("unverified", [])) | set(extra.unverified)
                    )
                    store.put("book", book_key, book_digest, saved_book)

            await pool.run(send)
            stats["asked"] += 1
            if saved_book is not None and not _missing_data(c, saved_book):
                if counted:
                    counted(False)
                done()

        jobs.append(write_book())

    parts = {p.id: names.get(p.id, p.name) for p in c.parts}
    first = shared_first(c)
    keep_more: set[str] = set()
    review: list[tuple[str, str, str, Chapter]] = []
    for ch in chapters:
        assert ch.entry is not None
        packs = chapter_parts(
            ch,
            read,
            scopes,
            parts.get(ch.part or "", ""),
            first=first,
            code_map=code_map,
            roles=roles,
        )
        pack = packs[0]
        digest = _digest(pack, read is not None)
        key = _key(repo, f"chapter:{ch.entry}")
        review.append(("chapter", key, digest, ch))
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
                    P.chapter_rules(True),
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
            review.append(("chapter_more", more_key, more_digest, ch))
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
                    P.chapter_rules(False),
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
    if consistency is not None:
        if on_review is not None:
            on_review()
        for kind, key, digest, ch in review:
            saved = store.get(kind, key, digest)
            if saved and consistency.chapter(ch.part or "", {s.node_id for s in ch.steps}, saved):
                store.put(kind, key, digest, saved)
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
    (front,), *chapters = wanted
    book = _reusable(store, *front)
    done = int(book is not None and not _missing_data(course(code_map), book))
    done += sum(
        1 for parts in chapters if all(_reusable(store, *part) is not None for part in parts)
    )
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
    first = shared_first(c)
    out: _Wanted = [
        [("book", _key(repo, "book"), _digest(book_pack(code_map, c, read, {}), sent), ())]
    ]
    for ch in c.chapters:
        if ch.kind != "feature":
            continue
        assert ch.entry is not None
        packs = chapter_parts(ch, read, scopes, first=first, code_map=code_map)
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


def _same_edition(head: dict[str, Any], other: dict[str, Any]) -> bool:
    """現行同士、または同じ指示・世代で作った以前の文だけをつなぐ。"""
    if not head.get("previous"):
        return not other.get("previous")
    return bool(other.get("previous")) and all(
        head.get(k) == other.get(k) for k in ("scoped", "settings")
    )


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
    current = packs[0]
    key = _key(repo, f"chapter:{chapter.entry}")
    saved = _shown(store, "chapter", key, _digest(current, sent))
    # 認可の根拠で圧縮や分割の位置も変わる。先頭が見つからない場合は旧版の材料で照合する。
    if (
        not saved
        and isinstance(store, incremental.ChapterStore)
        and store.reading
        and store.reading.old_context
    ):
        packs = chapter_parts(chapter, src, scopes, course_=c, code_map=code_map, pre_access=True)
        saved = store.previous("chapter", key, _digest(packs[0], sent))
    if not saved:
        return None
    # _shown は作り直し中に以前の文も返す。分割位置が変わっても番号を重ねない。
    nodes = {s.order: s.node_id for s in chapter.steps}

    def matching(part: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
        if not _same_edition(saved, payload):
            return []
        wanted = set(part["asked"])
        require_id = payload.get("scoped") or payload.get("previous")
        return [
            s
            for s in payload.get("steps", [])
            if s.get("step") in wanted
            and (not require_id or "node_id" in s)
            and s.get("node_id", nodes[s["step"]]) == nodes[s["step"]]
        ]

    steps = matching(packs[0], saved)
    # 先頭は章の導入なども表示する。続きは本文を採用したパートだけを数える。
    unverified = list(saved.get("unverified", []))
    for more in packs[1:]:
        got = _shown(
            store,
            "chapter_more",
            _more_key(repo, chapter.entry, more["part"]),
            _digest(more, sent),
        )
        if got and (matched := matching(more, got)):
            steps.extend(matched)
            unverified.extend(got.get("unverified", []))
    result = {**saved, "steps": steps, "unverified": list(dict.fromkeys(unverified))}
    route_access.apply(current, result)
    return result


def _recaps(
    chapter: Chapter,
    store: InsightStore,
    repo: str,
    src: Reader | None,
    scopes: ScopeReader | None,
    c: Course,
    code_map: CodeMap | None = None,
    *,
    head: dict[str, Any],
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
            if saved and _same_edition(head, saved):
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
        if saved.get("previous"):
            ai["previous"] = True
        if "data" in ai:
            rows = N.data_rows(saved)
            ai["data"] = [rows[cid] for cid in _required_classes(c) if cid in rows]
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
    recaps = _recaps(chapter, store, repo, src, scopes, c, code_map, head=saved)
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
    if saved.get("previous"):
        ai["previous"] = True
    return {
        **view,
        "steps": steps,
        "ai": {**ai, "unverified": saved.get("unverified", []), "origin": "llm"},
    }

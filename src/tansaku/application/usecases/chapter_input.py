"""機能の章の材料を組み、対象数と送信量の両方で順に分ける（ADR 0062・0076）。"""

from dataclasses import dataclass
from functools import cached_property
from typing import Any

from tansaku.application.usecases import architecture, chapter_context, route_access
from tansaku.application.usecases import definitions as defs
from tansaku.application.usecases import narrator_prompt as P
from tansaku.application.usecases.course import EXPLAIN, EXPLAINED, SHARED, Chapter, Course
from tansaku.application.usecases.source_tool import LINE_NO, Reader, source_lines
from tansaku.domain.map import CodeMap, NodeKind

MAX_MODULES = 12  # 章の材料に入れる、通るモジュールの役目の上限
RECAP_LINES = 30  # ほかの章で説明した関数の本文の行（流れの中で一言触れるため。Issue #182）
MAX_RECAP = 12
MAX_DEFS = 12  # 1 回の頼みで添える、使うクラスの定義の上限（Issue #267）
DEF_LINES = 40  # 定義の本文の行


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


def asked_steps(rows: list[dict[str, Any]], chapter_id: str, first: dict[str, str]) -> list[int]:
    """共有関数は最初の章の初出だけを、分割する前に選ぶ。"""
    seen: set[str] = set()
    asked = []
    for row in rows:
        node = row["node_id"]
        if row["status"] == EXPLAIN:
            asked.append(row["order"])
        elif row["status"] == SHARED and first.get(node) == chapter_id and node not in seen:
            seen.add(node)
            asked.append(row["order"])
    return asked


@dataclass
class ChapterInput:
    chapter: Chapter
    rows: list[dict[str, Any]]
    read: Reader | None
    part_name: str
    code_map: CodeMap | None
    roles: dict[str, str] | None

    @cached_property
    def access(self) -> str | None:
        return (
            route_access.evidence(self.code_map, self.chapter.entry, self.read)
            if self.code_map
            else None
        )

    @cached_property
    def guard_rows(self) -> dict[int, dict[str, Any]]:
        return {r["order"]: r for r in self.rows if r["depth"] == 1 and r.get("edge") == "depends"}

    @cached_property
    def guards(self) -> list[str]:
        return [r["node_id"] for r in self.guard_rows.values()]

    @cached_property
    def outline(self) -> dict[str, Any]:
        return chapter_context.outline(self.rows)

    def parts(
        self, first: dict[str, str], limit: int, *, pre_access: bool = False
    ) -> list[dict[str, Any]]:
        targets = asked_steps(self.rows, self.chapter.id, first)
        out: list[dict[str, Any]] = []

        def add(asked: list[int]) -> None:
            pack = self._pack(asked, len(out) + 1, pre_access=pre_access)
            rules = P.chapter_rules(not out)
            if pre_access and not out:
                rules = P.PRE_ACCESS_CHAPTER_RULES + "\n\n" + P.EXAMPLE_STEP
            if not asked or P.fits(rules, pack) or self._compact(pack, rules):
                out.append(pack)
                return
            mid = len(asked) // 2
            add(asked[:mid])
            add(asked[mid:])

        # 対象がなくても章の先頭は残す。
        for start in range(0, max(1, len(targets)), limit):
            add(targets[start : start + limit])
        return out

    def _pack(self, asked: list[int], part: int, *, pre_access: bool) -> dict[str, Any]:
        chapter = self.chapter
        head = part == 1
        pack: dict[str, Any]
        if head:
            explained = sum(r["status"] == EXPLAIN for r in self.rows)
            pack = {
                "kind": "chapter",
                "feature": self.part_name,
                "chapter": chapter.title,
                "entry": chapter.entry,
                "entries": list(chapter.entries),
                "guards": self.guards,
                "asked": asked,
                "asked_omitted": max(0, explained - len(asked)),
            }
        else:
            pack = {
                "kind": "chapter_more",
                "chapter": chapter.title,
                "entry": chapter.entry,
                "part": part,
                "asked": asked,
            }
        if not pre_access and self.access:
            pack["access_evidence"] = self.access
        pack["steps"] = _items(self.rows, asked, self.read, recap=head)
        _add_definitions(pack, self.rows, asked, self.read, self.code_map)
        if head and self.roles and self.code_map is not None:
            pack["modules"] = _modules(self.rows, self.roles, self.code_map)
        return pack

    def _compact(self, pack: dict[str, Any], rules: str) -> bool:
        """全体の経路を保って詳細を絞る。二分割が必要なときだけ False を返す。"""
        steps = pack["steps"]
        asked = pack["asked"]
        picked = set(asked)
        pack.update(self.outline)
        pack["guards"] = self.guards
        pack["steps"] = chapter_context.details(steps, asked, set(self.guard_rows))
        if pack["kind"] == "chapter":
            pack["outcomes"] = [[st["step"], st["exits"]] for st in steps if st.get("exits")]
        self._guard_sources(pack["steps"], picked)
        if P.fits(rules, pack):
            return True
        smaller = chapter_context.share_prefixes(self.outline)
        if smaller is not self.outline:
            pack.update(smaller)
            if P.fits(rules, pack):
                return True
        if "outcomes" in pack:
            del pack["outcomes"]
            if P.fits(rules, pack):
                return True
        pack["steps"] = [
            st for st in pack["steps"] if st["step"] in picked or st["step"] in self.guard_rows
        ]
        # 経路だけで超える場合と単独の対象は、送信前に語り役がエラーを知らせる。
        return (
            len(asked) == 1
            or P.fits(rules, pack)
            or not P.fits(rules, {"kind": pack["kind"], **smaller})
        )

    def _guard_sources(self, steps: list[dict[str, Any]], picked: set[int]) -> None:
        # 入口の依存の中身を、説明対象の外でも既存の抜粋枠内で優先する。
        remaining = MAX_RECAP
        for st in steps:
            if st["step"] in picked:
                continue
            st.pop("source", None)
            if st["step"] in self.guard_rows and remaining:
                r = self.guard_rows[st["step"]]
                src = source_lines(self.read, r["file"], r["line"], r["line_end"], RECAP_LINES)
                if src is not None:
                    st["source"] = src
                    remaining -= 1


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
        body = source_lines(read, r["file"], r["line"], r["line_end"])
        if body is None:
            continue
        plain = LINE_NO.sub("", body)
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
            shown = source_lines(read, *span, DEF_LINES) if span is not None else None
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
                source_lines(read, r["file"], r["line"], r["line_end"])
                if r["order"] in picked
                else None
            )
            if src is not None:
                item["source"] = src
        elif r["status"] in (EXPLAINED, SHARED):
            # ほかの章で説明した関数も、何をするかが分かるように中身を添える（文は頼まない）
            item["explained_in"] = r["ref"]
            item["exits"] = [x["text"] for x in r.get("exits", [])]
            if recap and n_recap < MAX_RECAP:
                src = source_lines(read, r["file"], r["line"], r["line_end"], RECAP_LINES)
                if src is not None:
                    item["source"] = src
                    n_recap += 1
        steps.append(item)
    return steps

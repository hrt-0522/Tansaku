"""Python の短い実装から、副作用を断定できない箇所を拾う（ADR 0098）。"""

import ast
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from tansaku.domain.map import CodeMap, EdgeKind, EdgeStatus, NodeKind

RETURN = "引数か定数を返すだけ"
ONCE = "受け取った関数を1回呼ぶだけ"
CANDIDATE = "呼び先は未確定。同名候補の本体は"
_ACTION = re.compile(
    r"(保存|永続化|書き込み|配送|発送|出荷|再試行|リトライ)"
    r"(?:を)?(?:する|します|して|し、|される|されます|行う|行います|$)"
)
_HINTS = {
    "保存": {"save", "store", "persist", "write"},
    "配送": {"ship", "dispatch", "deliver", "send"},
    "再試行": {"retry", "repeat"},
}


def _body(fn: ast.FunctionDef) -> str | None:
    if fn.decorator_list:
        return None
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args]
    match fn.body:
        case [ast.Return(value=ast.Name(id=name))] if name in args:
            return RETURN
        case [ast.Return(value=ast.Constant() | None)] | [ast.Pass()]:
            return RETURN
        case [
            ast.FunctionDef(
                name=inner,
                decorator_list=[],
                body=[ast.Return(value=ast.Call(func=ast.Name(id=called)))],
            ),
            ast.Return(value=ast.Name(id=result)),
        ] if inner == result and called in args:
            if sum(isinstance(n, ast.Call) for n in ast.walk(fn)) == 1:
                return ONCE
    return None


def _facts(source: str) -> dict[tuple[int, str], str]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return {}
    return {
        (fn.lineno, fn.name): fact
        for fn in ast.walk(tree)
        if isinstance(fn, ast.FunctionDef) and (fact := _body(fn))
    }


@dataclass
class Facts:
    bodies: dict[str, str]
    calls: dict[str, set[str]]
    denied: dict[str, set[str]] = field(default_factory=dict)

    def matching(self, subject: str, group: str) -> list[str]:
        keys = set(self.bodies)
        if subject:
            suffix = "." + subject
            direct = [k for k in keys if ("." + k).endswith(suffix)]
            if direct and any(self.bodies[k] for k in direct):
                return direct
            # クラスの場合はそのメソッド、関数の場合はその関数の呼び先に限る。
            callers = direct or [k for k in keys if k.rpartition(".")[0].endswith(suffix)]
            keys = {dst for src in callers for dst in self.calls.get(src, ())}
        return sorted(
            k
            for k in keys
            if k in self.denied.get(group, set())
            or _HINTS[group].intersection(k.split(".")[-1].lower().split("_"))
        )


class Evidence:
    def __init__(
        self, code_map: CodeMap, owners: dict[str, str], read: Callable[[str], str] | None
    ) -> None:
        self.read = read
        self.owners = owners
        self.files: dict[str, dict[tuple[int, str], str]] = {}
        self.nodes = {
            n.id: n
            for n in code_map.nodes
            if n.kind == NodeKind.FUNCTION and n.path.endswith(".py")
        }
        self.targets: dict[str, dict[str, str]] = defaultdict(dict)
        self.calls: dict[str, set[str]] = defaultdict(set)
        names: dict[str, list[str]] = defaultdict(list)
        if read is None:
            return
        for n in self.nodes.values():
            names[n.name].append(n.id)
            self.targets[owners[n.id]][n.id] = ""
        for edge in code_map.edges:
            if edge.kind not in (EdgeKind.CALLS, EdgeKind.DECORATED_BY):
                continue
            targets = self.targets[owners.get(edge.src, "")]
            if edge.dst and edge.dst in self.nodes:
                self.calls[edge.src].add(edge.dst)
                targets[edge.dst] = "" if edge.status == EdgeStatus.RESOLVED else CANDIDATE
            elif edge.status == EdgeStatus.UNRESOLVED and edge.raw:
                matches = names.get(edge.raw.split(".")[-1], [])
                if len(matches) == 1:
                    self.calls[edge.src].add(matches[0])
                    targets.setdefault(matches[0], CANDIDATE)

    def for_module(self, module: str) -> Facts:
        return self._collect(self.targets[module])

    def _collect(self, targets: dict[str, str]) -> Facts:
        bodies: dict[str, str] = {}
        if self.read is not None:
            for key, prefix in targets.items():
                n = self.nodes[key]
                if n.path not in self.files:
                    self.files[n.path] = _facts(self.read(n.path))
                fact = self.files[n.path].get((n.line_start, n.name))
                bodies[key] = prefix + fact if fact else ""
        return Facts(bodies, self.calls)

    def for_steps(self, steps: set[str]) -> Facts:
        return self._collect(
            {
                dst: self.targets[self.owners[key]][dst]
                for key in steps
                if key in self.nodes and self.read is not None
                for dst in (key, *self.calls.get(key, ()))
            }
        )


def _group(verb: str) -> str:
    if verb in ("配送", "発送", "出荷"):
        return "配送"
    if verb in ("再試行", "リトライ"):
        return "再試行"
    return "保存"


def _contradiction(text: str, facts: Facts) -> tuple[str, str] | None:
    for sentence in re.split(r"[。！？\n]", text):
        for action in _ACTION.finditer(sentence):
            if re.match(
                r"(?:いない|いません|おらず|いるわけ|とは|わけでは|かどうか|ため|よう|かは|可能性|と見せ)",
                sentence[action.end() :],
            ):
                continue
            verb = action[1]
            group = _group(verb)
            names = list(re.finditer(r"`@?([\w.]+)`", sentence[: action.start()]))
            subject = ""
            if names:
                subject = names[-1][1]
                method = re.match(
                    r"\s*の\s*([a-zA-Z_]\w*?)\s*(?:が|は|を|\s)", sentence[names[-1].end() :]
                )
                if method:
                    subject += "." + method[1]
            matches = facts.matching(subject, group)
            if not matches or any(
                not facts.bodies[k] or (facts.bodies[k].endswith(ONCE) and group != "再試行")
                for k in matches
            ):
                continue
            return matches[0], verb
    return None


def conflict(text: str, facts: Facts) -> str | None:
    found = _contradiction(text, facts)
    if not found:
        return None
    key, verb = found
    return f"{key}：{facts.bodies[key]}。{verb}すると断定せず、実装から分かることを書いてください。"


# 処理の順を表す接続と保存の断定が文末にそろう場合だけ、前の述語を終止形に戻す。
_SAVE_END = re.compile(
    r"(?P<verb>(?<=[をに一-龥ァ-ヶー])し|行い|行っ)(?:てから|た(?:後|あと)(?:に)?|て|(?=、))、?"
    r"(?:最後に)?(?:(?:DB|データベース|ファイル)(?:に|へ))?"
    r"(?:保存|永続化)(?P<ending>します|する)(?P<punct>[。！？\n]?)$"
)


def supported(text: str, facts: Facts, *, summary: bool = False) -> str:
    """食い違う文を除く。機能要約では独立して読める先行処理を残す。"""
    kept = []
    for part in re.split(r"(?<=[。！？\n])", text):
        if not conflict(part, facts):
            kept.append(part)
        elif summary and (end := _SAVE_END.search(part)):
            stem = part[: end.start()]
            ending = end["ending"]
            if end["verb"] != "し":
                ending = "行います" if ending == "します" else "行う"
            sentence = stem + ending + end["punct"]
            if stem.strip() and not conflict(sentence, facts):
                kept.append(sentence)
    return "".join(kept).strip()


def reconcile(
    row: dict[str, Any], fields: tuple[str, ...], facts: Facts, *, summary: bool = False
) -> bool:
    """正しい文を保ち、断定だけで構成された欄には実装から分かる範囲を書く。"""
    changed = False
    for column in fields:
        text = row.get(column)
        if not isinstance(text, str) or not (found := _contradiction(text, facts)):
            continue
        key, verb = found
        fact = facts.bodies[key]
        if fact.startswith(CANDIDATE):
            fallback = f"呼び先が確定しないため、{verb}するかは分かりません。"
        else:
            fallback = f"この処理は{fact}です。"
        row[column] = supported(text, facts, summary=summary) or fallback
        changed = True
    return changed


_DENIAL = re.compile(
    r"`([\w.]+)`[^。！？\n`]{0,60}?(保存|永続化|配送|発送|出荷|再試行|リトライ)(?:は|を)?(?:しない|しません|していない)"
)


class Consistency:
    """章ごとにたどった実装を機能別に集め、同じ根拠で概要と照合する。"""

    def __init__(self, evidence: Evidence) -> None:
        self.evidence = evidence
        self.features: dict[str, Facts] = defaultdict(lambda: Facts({}, evidence.calls))

    def chapter(self, feature: str, nodes: set[str], payload: dict[str, Any]) -> bool:
        facts = self.evidence.for_steps(nodes)
        scope = self.features[feature]
        scope.bodies.update(facts.bodies)
        # 章の否定は対象を絞る手掛かりだけに使い、実装の裏付けを必ず求める。
        for row in [payload, *payload.get("steps", [])]:
            for text in row.values():
                if not isinstance(text, str):
                    continue
                for name, verb in _DENIAL.findall(text):
                    group = _group(verb)
                    matches = facts.matching(name, group)
                    if len(matches) == 1 and facts.bodies[matches[0]]:
                        scope.denied.setdefault(group, set()).add(matches[0])
        changed = reconcile(payload, ("intro", "flow", "access"), facts)
        for step in payload.get("steps", []):
            local = self.evidence.for_steps({step["node_id"]}) if step.get("node_id") else facts
            changed |= reconcile(step, ("summary", "what", "why", "tip"), local)
        return changed

    def overview(self, payload: dict[str, Any]) -> bool:
        calls = self.evidence.calls
        all_bodies = {}
        changed = False
        for feature, scope in self.features.items():
            all_bodies.update(scope.bodies)
            if feature in payload["features"]:
                changed |= reconcile(
                    payload["features"][feature], ("summary",), scope, summary=True
                )
        changed |= reconcile(
            payload["overview"], ("purpose", "how_to_read"), Facts(all_bodies, calls)
        )
        return changed

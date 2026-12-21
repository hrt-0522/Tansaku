"""Python の短い実装から、副作用を断定できない箇所を拾う（ADR 0098）。"""

import ast
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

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
            k for k in keys if _HINTS[group].intersection(k.split(".")[-1].lower().split("_"))
        )


class Evidence:
    def __init__(
        self, code_map: CodeMap, owners: dict[str, str], read: Callable[[str], str] | None
    ) -> None:
        self.read = read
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
        facts: dict[str, str] = {}
        if self.read is None:
            return Facts(facts, self.calls)
        for key, prefix in self.targets[module].items():
            n = self.nodes[key]
            if n.path not in self.files:
                self.files[n.path] = _facts(self.read(n.path))
            fact = self.files[n.path].get((n.line_start, n.name))
            facts[key] = prefix + fact if fact else ""
        return Facts(facts, self.calls)


def conflict(text: str, facts: Facts) -> str | None:
    for sentence in re.split(r"[。！？\n]", text):
        for action in _ACTION.finditer(sentence):
            if re.match(
                r"(?:いない|いません|おらず|いるわけ|とは|わけでは|かどうか|ため|よう|かは|可能性|と見せ)",
                sentence[action.end() :],
            ):
                continue
            verb = action[1]
            group = (
                "配送"
                if verb in ("配送", "発送", "出荷")
                else "再試行"
                if verb in ("再試行", "リトライ")
                else "保存"
            )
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
            key = matches[0]
            return f"{key}：{facts.bodies[key]}。{verb}すると断定せず、実装から分かることを書いてください。"
    return None


def supported(text: str, facts: Facts) -> str:
    """最後の試行でも食い違う文だけを除く。"""
    return "".join(
        part for part in re.split(r"(?<=[。！？\n])", text) if not conflict(part, facts)
    ).strip()

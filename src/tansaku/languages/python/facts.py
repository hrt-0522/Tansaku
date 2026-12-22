"""読み取った事実。読む道具（tree-sitter など）が作り、結びつけ役が使う。"""

from __future__ import annotations

from dataclasses import dataclass, field


# 式（呼び出し先や代入の右辺）を道具に寄らない形で持つ
@dataclass(frozen=True)
class Name:
    id: str


@dataclass(frozen=True)
class Attr:
    base: Expr
    attr: str


@dataclass(frozen=True)
class Call:
    func: Expr
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()


@dataclass(frozen=True)
class Subscript:
    base: Expr
    items: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class Str:
    value: str


@dataclass(frozen=True)
class Concat:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class DictLit:
    values: tuple[Expr, ...]


@dataclass(frozen=True)
class Lit:
    type_name: str  # 組み込みの型の名前
    strings: tuple[str, ...] | None = None  # 全要素が文字列リテラルのときだけ
    items: tuple[Expr, ...] | None = None


@dataclass(frozen=True)
class Ann:
    """型注釈のある値（`x: Foo` や `x: Foo = ...`）。"""

    ann: Expr
    value: Expr | None = None


@dataclass(frozen=True)
class Elem:
    """回したものの要素（`for x in xs` の x）。"""

    base: Expr
    end_line: int


@dataclass(frozen=True)
class Other:
    text: str


Expr = Name | Attr | Call | Subscript | Str | Concat | DictLit | Lit | Ann | Elem | Other


@dataclass(frozen=True)
class TypeFact:
    text: str
    line: int
    name: Expr | None  # 単独の名前か修飾名だけを結ぶ。複合型の一部を全体とみなさない


@dataclass
class DefFact:
    qualname: str
    kind: str  # class / function
    name: str
    parent: str
    line_start: int
    line_end: int
    decorators: list[Expr] = field(default_factory=list)
    bases: list[Expr] = field(default_factory=list)
    params: list[str] = field(default_factory=list)
    param_types: dict[str, Expr] = field(default_factory=dict)  # 型注釈
    returns: Expr | None = None  # 戻り値の型注釈
    signature_calls: list[Call] = field(default_factory=list)  # 既定値・型注釈の中の呼び出し
    redefines: str | None = None  # 同じ名前で定義し直したとき、最初の定義の qualname
    return_annotation: TypeFact | None = None
    response_models: dict[int, TypeFact] = field(default_factory=dict)  # デコレーターの位置ごと


@dataclass
class ImportFact:
    alias: str | None  # 束ねる名前。`from x import *` は None
    target: str  # 絶対の名前（相対はここで解いておく）
    raw: str
    line: int
    star: bool = False
    scope: str = ""  # 関数の中の import は、その関数で束ねる


@dataclass
class CallFact:
    scope: str
    call: Call
    text: str
    line: int


@dataclass
class AssignFact:
    scope: str
    target: str  # 名前か `self.<属性>`
    value: Expr
    line: int


@dataclass
class RefFact:
    scope: str
    expr: Expr
    line: int


@dataclass
class ModuleFacts:
    module: str
    path: str
    is_package: bool
    line_end: int
    has_main_guard: bool = False
    defs: list[DefFact] = field(default_factory=list)
    imports: list[ImportFact] = field(default_factory=list)
    calls: list[CallFact] = field(default_factory=list)
    assigns: list[AssignFact] = field(default_factory=list)
    refs: list[RefFact] = field(default_factory=list)
    raises: list[RefFact] = field(default_factory=list)
    ambiguous_name: str | None = None  # 同一プロジェクト内で重なった、区別する前の名前

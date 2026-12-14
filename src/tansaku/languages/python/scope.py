"""関数・クラスの中身の事実（Issue #131、ADR 0048）。読む道具がその場で作り、画面に出す。

地図には入れない。1 つのファイルを開いたときに、その定義の中だけを読む。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Var:
    """引数か、中で作る変数か、クラスの属性。"""

    name: str
    kind: str  # param・*args・**kwargs・assign・for・with・except・import・def・class・walrus
    line: int  # 最初に出てくる行
    annotation: str | None = None
    default: str | None = None
    assigned: list[int] = field(default_factory=list)  # 値を入れる行
    used: list[int] = field(default_factory=list)  # 読む行


@dataclass
class AttrUse:
    """self.<名前> の、この関数の中での書く行と読む行。"""

    name: str
    assigned: list[int] = field(default_factory=list)
    used: list[int] = field(default_factory=list)


@dataclass
class Block:
    """関数の中の分かれ道（if・elif・else・for・while・with・try・except・finally・match・case）。"""

    kind: str
    line: int
    line_end: int
    depth: int  # 元のコードの字下げの段（関数の本文が 0。elif・except は元の文と同じ段）
    label: str  # 頭の行（: は除く。80 字まで）


@dataclass
class Exit:
    """関数から出る行（return・raise・yield）。"""

    kind: str
    line: int
    text: str  # その行（80 字まで）
    depth: int = 0  # 元のコードの字下げの段（Block.depth と同じ数え方）


@dataclass
class FunctionScope:
    name: str
    line: int
    line_end: int
    params: list[Var] = field(default_factory=list)
    locals: list[Var] = field(default_factory=list)
    attrs: list[AttrUse] = field(default_factory=list)  # self（最初の引数）の属性
    returns: list[int] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    exits: list[Exit] = field(default_factory=list)


@dataclass
class SetIn:
    line: int
    method: str


@dataclass
class InstanceAttr:
    """インスタンスの属性。どのメソッドのどの行で入れ、どこで読むか。"""

    name: str
    annotation: str | None = None
    set_in: list[SetIn] = field(default_factory=list)
    used: list[int] = field(default_factory=list)


@dataclass
class ClassScope:
    name: str
    line: int
    line_end: int
    bases: list[str] = field(default_factory=list)
    class_vars: list[Var] = field(default_factory=list)
    attrs: list[InstanceAttr] = field(default_factory=list)


Scope = FunctionScope | ClassScope

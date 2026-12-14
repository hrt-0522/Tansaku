"""関数・クラスの中身を取り出す（Issue #131）。tree-sitter でその場で読む。"""

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.languages.python.scope import ClassScope, FunctionScope

SRC = '''\
import os


class Store:
    """品物を置く。"""

    limit: int = 10
    kind = "memory"

    def __init__(self, path: str, size: int = 3) -> None:
        self.path = path
        self.items: list[str] = []
        self._size = size

    def add(self, item, *rest, force=False, **opts):
        if len(self.items) >= self.limit and not force:
            raise ValueError(item)
        total = 0
        for i, x in enumerate(rest):
            total += i
        with open(self.path) as fh:
            head = fh.read()
        try:
            n = int(head)
        except ValueError as err:
            n = 0
        import json as js

        def inner(y):
            return y + total

        self.items.append(item)
        self.count = len(self.items)
        return inner(n), js, opts, err
'''


def _reader() -> TreeSitterScopeReader:
    return TreeSitterScopeReader()


def _by(items, name):  # type: ignore[no-untyped-def]
    return next(v for v in items if v.name == name)


def test_引数は_型と既定値と_使う行を出す() -> None:
    f = _reader().inside(SRC, 10, 13)
    assert isinstance(f, FunctionScope)
    assert [p.name for p in f.params] == ["self", "path", "size"]
    path = _by(f.params, "path")
    assert path.annotation == "str"
    assert path.used == [11]
    size = _by(f.params, "size")
    assert size.default == "3"
    assert size.annotation == "int"


def test_いろいろな引数の書き方() -> None:
    f = _reader().inside(SRC, 15, 34)
    assert isinstance(f, FunctionScope)
    names = [(p.name, p.kind) for p in f.params]
    assert names == [
        ("self", "param"),
        ("item", "param"),
        ("rest", "*args"),
        ("force", "param"),
        ("opts", "**kwargs"),
    ]
    assert _by(f.params, "force").default == "False"
    assert _by(f.params, "item").used == [17, 32]


def test_中で作る変数を_作り方と行つきで出す() -> None:
    f = _reader().inside(SRC, 15, 34)
    assert isinstance(f, FunctionScope)
    kinds = {v.name: v.kind for v in f.locals}
    assert kinds == {
        "total": "assign",
        "i": "for",
        "x": "for",
        "fh": "with",
        "head": "assign",
        "n": "assign",
        "err": "except",
        "js": "import",
        "inner": "def",
    }
    total = _by(f.locals, "total")
    assert total.assigned == [18, 20]
    assert total.used == [30]  # 中の関数から読む
    assert _by(f.locals, "n").assigned == [24, 26]
    assert _by(f.locals, "head").used == [24]
    assert f.returns == [34]


def test_self_の属性を_書く行と読む行で出す() -> None:
    f = _reader().inside(SRC, 15, 34)
    assert isinstance(f, FunctionScope)
    attrs = {a.name: (a.assigned, a.used) for a in f.attrs}
    assert attrs["count"] == ([33], [])
    assert attrs["items"] == ([], [16, 32, 33])
    assert attrs["path"] == ([], [21])
    assert attrs["limit"] == ([], [16])


def test_クラスは_クラスの属性と_インスタンスの属性を出す() -> None:
    c = _reader().inside(SRC, 4, 34)
    assert isinstance(c, ClassScope)
    cv = {v.name: (v.annotation, v.assigned) for v in c.class_vars}
    assert cv == {"limit": ("int", [7]), "kind": (None, [8])}
    attrs = {a.name: a for a in c.attrs}
    assert list(attrs) == ["path", "items", "_size", "count"]  # 最初に入れた順
    assert attrs["items"].annotation == "list[str]"
    assert [(s.line, s.method) for s in attrs["items"].set_in] == [(12, "__init__")]
    assert attrs["items"].used == [16, 32, 33]
    assert attrs["count"].set_in[0].method == "add"


def test_定義が見つからなければ_None() -> None:
    assert _reader().inside(SRC, 1, 1) is None

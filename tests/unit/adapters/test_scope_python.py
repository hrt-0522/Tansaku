"""関数・クラスの中身を取り出す（Issue #131）。tree-sitter でその場で読む。"""

from typing import Any

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.languages.python.scope import ClassScope, FunctionScope, Var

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


def _by(items: list[Var], name: str) -> Var:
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


def test_関数の中の分かれ道と出口の行() -> None:
    s = TreeSitterScopeReader().inside(SRC, 15, 34)
    assert isinstance(s, FunctionScope)
    assert [(b.kind, b.line, b.line_end, b.depth, b.label) for b in s.blocks] == [
        ("if", 16, 17, 0, "if len(self.items) >= self.limit and not force"),
        ("for", 19, 20, 0, "for i, x in enumerate(rest)"),
        ("with", 21, 22, 0, "with open(self.path) as fh"),
        ("try", 23, 26, 0, "try"),
        ("except", 25, 26, 0, "except ValueError as err"),
    ]
    # 中の関数（inner）の return は数えない
    assert [(x.kind, x.line, x.text) for x in s.exits] == [
        ("raise", 17, "raise ValueError(item)"),
        ("return", 34, "return inner(n), js, opts, err"),
    ]


def test_elif_と_else_は_if_と同じ字下げ() -> None:
    src = "def f(x):\n    if x > 1:\n        return 1\n    elif x:\n        y = 2\n    else:\n        raise KeyError\n    return y\n"
    s = TreeSitterScopeReader().inside(src, 1, 8)
    assert isinstance(s, FunctionScope)
    assert [(b.kind, b.line, b.depth) for b in s.blocks] == [
        ("if", 2, 0),
        ("elif", 4, 0),
        ("else", 6, 0),
    ]
    assert [(x.kind, x.depth) for x in s.exits] == [("return", 1), ("raise", 1), ("return", 0)]


def test_深さは元のコードの字下げどおり() -> None:
    """try の中の return は 1 段、except は try と同じ段、case は match より 1 段（Issue #200）。"""
    src = (
        "def f(req, xs):\n"  # 1
        "    try:\n"  # 2
        "        return go(req)\n"  # 3
        "    except E as exc:\n"  # 4
        "        raise Api(exc) from None\n"  # 5
        "    finally:\n"  # 6
        "        pass\n"  # 7
        "    for x in xs:\n"  # 8
        "        if x:\n"  # 9
        "            yield x\n"  # 10
        "    else:\n"  # 11
        "        match req:\n"  # 12
        "            case 1:\n"  # 13
        "                return 1\n"  # 14
    )
    s = TreeSitterScopeReader().inside(src, 1, 14)
    assert isinstance(s, FunctionScope)
    assert [(b.kind, b.line, b.depth) for b in s.blocks] == [
        ("try", 2, 0),
        ("except", 4, 0),
        ("finally", 6, 0),
        ("for", 8, 0),
        ("if", 9, 1),
        ("else", 11, 0),
        ("match", 12, 1),
        ("case", 13, 2),
    ]
    assert [(x.kind, x.line, x.depth) for x in s.exits] == [
        ("return", 3, 1),
        ("raise", 5, 1),
        ("yield", 10, 2),
        ("return", 14, 3),
    ]


def test_多くのスレッドから同時に読んでも落ちない() -> None:
    """同時に来た要求で構文解析器を取り合わない（Issue #180）。"""
    from concurrent.futures import ThreadPoolExecutor

    reader = TreeSitterScopeReader()
    body = "\n".join(f"    x{i} = {i}" for i in range(1500))
    text = f"def f():\n{body}\n    return x0\n"
    end = text.count("\n")

    def one(_: int) -> int:
        got = reader.inside(text, 1, end)
        assert isinstance(got, FunctionScope)
        return len(got.exits)

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(one, range(32))) == [1] * 32


def test_複数行にまたがる出口と条件は_1_行にまとめる() -> None:
    """「raise HTTPException(」で切らない（Issue #202）。長いものは 80 字で … を付ける。"""
    src = (
        "def f(user):\n"
        "    if (\n"
        "        user is None\n"
        "        or not user.ok\n"
        "    ):  # 見せない\n"
        "        raise HTTPException(\n"
        "            status_code=400,\n"
        '            detail="Inactive user",\n'
        "        )\n"
        "    return Message(message='" + "x" * 90 + "')\n"
    )
    s = TreeSitterScopeReader().inside(src, 1, 10)
    assert isinstance(s, FunctionScope)
    assert s.blocks[0].label == "if (user is None or not user.ok)"
    assert s.exits[0].text == 'raise HTTPException(status_code=400, detail="Inactive user")'
    assert len(s.exits[1].text) == 80 and s.exits[1].text.endswith("…")


def test_同じ中身と範囲なら_2_回目は構文解析しない(monkeypatch: pytest.MonkeyPatch) -> None:
    """章を開くたびに同じ関数を読み直して遅くならないように（Issue #218）。"""
    reader = TreeSitterScopeReader()
    first = reader.inside(SRC, 15, 34)
    calls: list[int] = []
    real = reader._parser

    def counting() -> Any:
        calls.append(1)
        return real()

    monkeypatch.setattr(reader, "_parser", counting)
    again = reader.inside(SRC, 15, 34)
    assert calls == []
    assert again is first  # 覚えた答えをそのまま返す（呼ぶ側は書き換えない約束）
    other = reader.inside(SRC + "\n", 15, 34)
    assert calls == [1] and other == first


def test_同じファイルの別の関数は_構文解析を_1_回で済ませる(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = TreeSitterScopeReader()
    calls: list[int] = []
    real = reader._parser

    def counting() -> Any:
        calls.append(1)
        return real()

    monkeypatch.setattr(reader, "_parser", counting)
    assert reader.inside(SRC, 10, 13) is not None
    assert reader.inside(SRC, 15, 34) is not None
    assert calls == [1]

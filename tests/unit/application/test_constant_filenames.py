"""実行せずに組み立てられるファイル名の照合（#322）。"""

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases.narrator import known_for
from tansaku.domain import narration as N


def check(body: str, term: str = "writer.json") -> N.Checked:
    lines = ["def save(name, suffix):", *("    " + line for line in body.splitlines())]
    source = "\n".join(f"{i}|{line}" for i, line in enumerate(lines, 12))
    pack = {"steps": [{"step": 7, "source": source}]}
    known = known_for(pack, set(), TreeSitterScopeReader())
    row = {"step": 7, "summary": "保存します。", "what": f"`{term}` に書きます。"}
    return N.check_more({"steps": [row]}, [7], known, final=False)


@pytest.mark.parametrize(
    "body",
    [
        'return "writer" + ".json"',
        'filename = "writer" ".json"',
        'stem = "writer"\next = "json"\nreturn f"{stem}.{ext}"',
        'stem = "writer"\ncopy = stem\nreturn open(copy + ".json", "w")',
        'ext = ".json"\nreturn Path("writer" + ext)',
        'stem = "writer"\npath = root / (stem + ".json")',
        'stem = "writer"\nwith open(f"{stem}.json") as stream:\n    pass',
    ],
)
def test_固定値だけから組み立てたファイル名を認める(body: str) -> None:
    got = check(body)
    assert got.value is not None, got.problems
    assert not got.unverified


@pytest.mark.parametrize(
    "body",
    [
        'return name + ".json"',
        'stem = input()\nreturn f"{stem}.json"',
        'stem = "writer"\nstem = name\nreturn stem + ".json"',
        'stem = "writer"\nif name:\n    stem = name\nreturn stem + ".json"',
        'stem = "writer"\next = ".json"\nreturn stem',
        'stem = "writer"\nreturn f"{stem!r}.json"',
        'return ("writer" + ".json") + suffix',
        'return f"writer.json{suffix}"',
        'return "writer.json.bak"',
        'return "writer" + ".jsonl"',
        'return "writer" + ".txt"',
        'def inner(): return "writer" + ".json"',
        '# return "writer" + ".json"\npass',
        'text = \'"writer" + ".json"\'',
        'a = b\nb = a\nreturn a + ".json"',
        'a = a\nreturn f"{a}.json"',
        'return ("writer" + ".json"',
        "return " + "(" * 20 + '"writer"' + ")" * 20 + ' + ".json"',
        "#" + "x" * 10000 + '\nreturn "writer" + ".json"',
        'a = "w"\n' + "a = a + a\n" * 40 + 'return a + ".json"',
    ],
)
def test_不明な値や別の名前や上限超過は未確認(body: str) -> None:
    got = check(body)
    assert got.value is None and got.unverified == ["writer.json"]


@pytest.mark.parametrize(
    "term", ["Writer.json", "writer.js", "riter.json", "writer.json()", "writer.json.bak"]
)
def test_組み立てた名前の完全一致だけを認める(term: str) -> None:
    assert check('return "writer" + ".json"', term).unverified == [term.removesuffix("()")]


def test_章と続きでステップを区別しヘッダーと下線と原文を保つ() -> None:
    source = """def save(request):
    _, value = pair()
    stem = "writer"
    path = f"{stem}.json"
    return request.headers["host"], value
"""
    pack = {
        "steps": [{"step": 3, "source": source}, {"step": 9, "source": "def other(): return 0"}]
    }
    known = known_for(pack, set(), TreeSitterScopeReader())
    first = {
        "step": 3,
        "summary": "保存します。",
        "what": "`writer.json` と `Host` と `_` を扱います。",
    }
    other = {"step": 9, "summary": "返します。", "what": "結果を返します。"}
    raw = {
        "intro": "概要です。",
        "access": "誰でも使えます。",
        "prerequisites": [],
        "steps": [other, first],
        "flow": "順に進みます。",
        "pitfalls": [],
        "questions": [],
    }
    assert "writer.json" not in known.blob
    for validate in (N.check_chapter, N.check_more):
        other["what"] = "結果を返します。"
        assert validate(raw, [3, 9], known, final=False).value is not None
        other["what"] = "`writer.json` に保存します。"
        assert validate(raw, [3, 9], known, final=True).unverified == ["writer.json"]


def test_ハイフンを含む名前も拡張子まで確認する() -> None:
    body = 'return "report-writer" + ".json"'
    assert not check(body, "report-writer.json").unverified
    assert check(body, "report-writer.csv").unverified == ["report-writer.csv"]


def test_ファイル名以外の文字列と引用は従来どおり() -> None:
    source = 'def load(): return fetch("/v1.0/orders", "settings.key")'
    known = known_for({"steps": [{"step": 2, "source": source}]}, set(), TreeSitterScopeReader())
    assert "/v1.0/orders" in known
    assert "settings.key" in known
    assert not N.foreign_code(f"```python\n{source}\n```", known.blob)


def test_式の節数と組み立てる長さに上限を置く() -> None:
    assert check("x = 0\n" * 150 + 'return "writer" + ".json"').unverified
    reader = TreeSitterScopeReader()
    for n in (115, 116):
        name = "w" * n
        files, _ = reader.constant_filenames(f'def f(): return "{name}" + ".json"')
        assert files == ({name + ".json"} if n == 115 else set())


@pytest.mark.parametrize(
    "body",
    [
        'return "writer.json" + suffix',
        'return "writer.json" ".bak"',
        'return f"{name}writer.json"',
        'stem = "writer"\nreturn f"{stem=}.json"',
        'stem = "writer"\nreturn f"{stem:>12}.json"',
        'stem = "writer"\nreturn stem.replace("a", "b") + ".json"',
        'stem = "writer"\nreturn f"{stem}.json.bak"',
        'stem = "writer"\nreturn f"{stem}.json" + name',
        'return f"writer.json{suffix}" if name else "other"',
        'return open(f"writer.json{suffix}")',
    ],
)
def test_組み立て途中の断片を根拠にしない(body: str) -> None:
    assert check(body).unverified == ["writer.json"]


def test_別の関数の定数や説明文から組み立てず保存用の材料も変えない() -> None:
    from tansaku.application.usecases.narrator import _digest

    pack = {
        "readme": 'stem = "writer"',
        "steps": [
            {"step": 1, "source": 'def first(): stem = "writer"'},
            {"step": 2, "source": 'def second(stem): return f"{stem}.json"'},
        ],
    }
    before = _digest(pack, True)
    known = known_for(pack, set(), TreeSitterScopeReader())
    row = {"step": 2, "summary": "保存します。", "what": "`writer.json` に書きます。"}
    assert N.check_more({"steps": [row]}, [2], known, final=True).unverified == ["writer.json"]
    assert _digest(pack, True) == before

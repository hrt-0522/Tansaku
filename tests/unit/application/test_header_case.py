"""章のステップに書かれた HTTP ヘッダー名の照合（#321）。"""

import pytest

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases.narrator import known_for
from tansaku.domain import narration as N


def check(source: str, term: str, *, final: bool = True) -> N.Checked:
    pack = {"steps": [{"step": 7, "source": source}]}
    known = known_for(pack, set(), TreeSitterScopeReader())
    row = {"step": 7, "summary": "値を確認します。", "what": f"`{term}` を使います。"}
    return N.check_more({"steps": [row]}, [7], known, final=final)


@pytest.mark.parametrize(
    "source,term",
    [
        ('12|    async def f(request):\n13|        return request.headers.get("host")', "Host"),
        ("def f(request): return request.headers['Host']", "hOsT"),
        ('def f(response): response.headers["HOST"] = value', "host"),
        ('def f(req: Request): return req.headers.get("host", "")', "HOST"),
        ('def f(res: Response): res.headers["content-type"] = value', "Content-Type"),
        ('def f(h: Headers): return h.get("host")', "Host"),
    ],
)
def test_ヘッダー名に限って大小を区別しない(source: str, term: str) -> None:
    got = check(source, term, final=False)
    assert got.value is not None, got.problems
    assert not got.unverified


@pytest.mark.parametrize(
    "body",
    [
        'return {"host": value}',
        'return headers.get("host")',
        'return config.headers.get("host")',
        'return request.query_params.get("host")',
        'return request.headers.get("other", "host")',
        'response.headers["other"] = "host"',
        "return request.headers.get(host)",
        'return request.headers["hostname"]',
        'return request.headers.get(f"{host}")',
        'return request.headers.get("x-host")',
        'return request.headers.get("hoſt")',
        "return host",
        '# request.headers.get("host")\n    pass',
        """return 'request.headers.get("host")'""",
        'def inner(): return request.headers["host"]',
        'return lambda: request.headers["host"]',
        'request = config\n    return request.headers["host"]',
        'request.headers = {}\n    return request.headers["host"]',
        'return request.headers.get("host"',
    ],
)
def test_ヘッダーの根拠がないときは未確認(body: str) -> None:
    assert check(f"def f(request, response, headers):\n    {body}", "Host").unverified == ["Host"]


def test_型が異なる場合や呼び出しには広げない() -> None:
    assert check('def f(request: Config): return request.headers["host"]', "Host").unverified
    assert check('def f(request): return request.headers["host"]', "Host()").unverified
    assert check('def f(request): return request.headers["host"]', "X-Missing").unverified
    assert check('def f(request): return request.headers["host"]', "Ghost").unverified


def test_回答順にかかわらず同じ番号の関数だけを使う() -> None:
    pack = {
        "steps": [
            {"step": 3, "source": 'def first(request): return request.headers["host"]'},
            {"step": 8, "source": 'def second(): return config["port"]'},
        ]
    }
    known = known_for(pack, set(), TreeSitterScopeReader())
    first = {"step": 3, "summary": "値を取得します。", "what": "`Host` を読みます。"}
    second = {"step": 8, "summary": "値を取得します。", "what": "設定を読みます。"}
    raw = {
        "intro": "処理を説明します。",
        "access": "誰でも使えます。",
        "prerequisites": [],
        "steps": [second, first],
        "flow": "順に進みます。",
        "pitfalls": [],
        "questions": [],
    }
    for validate in (N.check_chapter, N.check_more):
        second["what"] = "設定を読みます。"
        assert validate(raw, [3, 8], known, final=False).value is not None
        second["what"] = "`Host` と `host` を読みます。"
        got = validate(raw, [3, 8], known, final=False)
        assert got.value is None and got.unverified == ["Host", "host"]
        assert "steps[1].what" in got.problems[0]
    raw["intro"] = "`Host` を調べます。"
    second["what"] = "設定を読みます。"
    assert N.check_chapter(raw, [3, 8], known, final=True).unverified == ["Host"]


@pytest.mark.parametrize(
    "source, term",
    [
        ('def f(request): return request.headers["Host-Forwarded"]', "Host"),
        ('def f(request): return request.headers.get("x-id")', "X-Other"),
        ("def f(request): return request.headers.get(key)", "X-Other"),
        ('def f(request): return request.headers.get("host")', "X-HOST"),
        ('def f(request):\n    # request.headers["Host"]\n    pass', "Host"),
        ('def f(request): return request.headers.get("Höst")', "HÖST"),
    ],
)
def test_ヘッダー名の一部やコメントや不明なキーは使わない(source: str, term: str) -> None:
    assert check(source, term).unverified == [term]


def test_ヘッダー以外の名前と下線は従来どおり() -> None:
    source = 'def f(request):\n    _, value = pair()\n    return request.headers["host"]'
    for term in ("Host", "value", "_"):
        assert not check(source, term).unverified
    for term in ("Value", "REQUEST", "Host.get"):
        assert check(source, term).unverified == [term]


def test_引用元と関数名は保ちヘッダー名を共有しない() -> None:
    source = """def f(request):
    def calculate():
        return request.headers['Host']
    return request.headers['host']"""
    known = known_for({"steps": [{"step": 1, "source": source}]}, set(), TreeSitterScopeReader())
    assert "calculate" in known
    assert "host" not in known
    assert N.foreign_code("```python\nreturn request.headers['host']\n```", known.blob) == []


def test_ソースを読めない場合は大小を変えない() -> None:
    pack = {"steps": [{"step": 1, "source": 'def f(request): return request.headers["host"]'}]}
    known = known_for(pack, set())
    row = {"step": 1, "summary": "確認します。", "what": "`Host` を使います。"}
    assert N.check_more({"steps": [row]}, [1], known, final=True).unverified == ["Host"]


def test_ハイフンを含む名前も別のステップに持ち込まない() -> None:
    pack = {
        "steps": [
            {"step": 2, "source": 'def f(request): return request.headers["x-token"]'},
            {"step": 9, "source": "def other(): return 1"},
        ]
    }
    row = {"step": 9, "summary": "確認します。", "what": "`X-Token` を使います。"}
    known = known_for(pack, set(), TreeSitterScopeReader())
    assert N.check_more({"steps": [row]}, [9], known, final=True).unverified == ["X-Token"]

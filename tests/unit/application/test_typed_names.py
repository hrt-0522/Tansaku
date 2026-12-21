"""解説に書かれた型名と、渡したコードのインスタンス名の照合（#319）。"""

import pytest

from tansaku.application.usecases.narrator import known_for
from tansaku.domain.narration import check_more


def unverified(source: str, *terms: str, **extra: object) -> list[str]:
    known = known_for({"steps": [{"source": source}], **extra}, set())
    what = "、".join(f"`{term}`" for term in terms) + " を使います。"
    step = {"step": 1, "summary": "値を調べます。", "what": what}
    checked = check_more({"steps": [step]}, [1], known, final=True)
    assert checked.value is not None
    return checked.unverified


@pytest.mark.parametrize(
    "source",
    [
        "8|    def run(self, path: Path):\n9|        return path.resolve()",
        "from pathlib import Path as P\np = P('.')\np.resolve()",
        "import pathlib\np = pathlib.Path('.')\np.resolve()",
        "def run():\n    p: Path = get_path()\n    return p.resolve()",
    ],
)
def test_method(source: str) -> None:
    assert unverified(source, "Path.resolve()", "Path.missing", "Other.resolve") == [
        "Path.missing",
        "Other.resolve",
    ]


def test_attribute_and_definition() -> None:
    source = "def save(result: NodeResult):\n    return result.updates"
    assert unverified(source, "NodeResult.updates", "NodeResult.update") == ["NodeResult.update"]
    assert unverified(
        "",
        "NodeResult.updates",
        "NodeResult.apply",
        "NodeResult.missing",
        definitions=[
            {
                "id": "m.NodeResult",
                "source": "3|class NodeResult:\n4|    updates: dict\n5|    def apply(self): ...",
            }
        ],
    ) == ["NodeResult.missing"]


@pytest.mark.parametrize(
    "source",
    [
        "def f(p: Other): return p.resolve()",
        "def f(p): return p.resolve()",
        "def f(p: Path): pass\ndef g(p): return p.resolve()",
        "def f(p: Path):\n    p = unknown()\n    return p.resolve()",
        "def f(p: Path):\n    if flag: p = other\n    return p.resolve()",
        "def f(p: Path): return [p.resolve() for p in items]",
        "def f(p: Path): return p.resolve_later()",
        "OtherPath.resolve()",
        "Path.resolve_later()",
        "def broken(p: Path):\n    p.resolve(",
    ],
)
def test_no_guess(source: str) -> None:
    assert unverified(
        source, "Path.resolve", readme="p: Path\np.resolve()", definitions=[{"source": "p: Path"}]
    ) == ["Path.resolve"]


def test_module_import_outside_step() -> None:
    pack = {
        "steps": [
            {"id": "m.run", "source": "4|def run():\n5|    p = P('.')\n6|    return p.resolve()"}
        ]
    }
    known = known_for(
        pack, set(), imports=lambda node: {"P": "pathlib.Path"} if node == "m.run" else {}
    )
    assert "Path.resolve" in known
    assert "Path.resolve" not in known_for(pack, set())


def test_constructor_and_instance_field() -> None:
    source = """class NodeResult:
    def __init__(self):
        self.updates = {}

r = NodeResult()
r.apply()
"""
    assert unverified(source, "NodeResult.updates", "NodeResult.apply", "NodeResult.other") == [
        "NodeResult.other"
    ]


def test_imported_class_requires_matching_definition() -> None:
    source = "from data import NodeResult as R\nr = R()\nprint(r.updates)"
    for module, expected in [("data", []), ("other", ["NodeResult.updates"])]:
        assert (
            unverified(
                source,
                "NodeResult.updates",
                definitions=[{"id": f"{module}.NodeResult", "source": "class NodeResult: pass"}],
            )
            == expected
        )


def test_module_bindings() -> None:
    from tansaku.languages.python.typed_names import module_imports

    source = "from pathlib import Path as P\nimport pathlib as lib\nP = factory"
    assert module_imports(source) == {"lib": "pathlib"}
    assert module_imports("from pathlib import Path\nif flag:\n    import custom as Path") == {}


def test_unknown_annotation_and_shadowed_import() -> None:
    source = "from pathlib import Path\ndef f(p: Any, *Path):\n    p.resolve()\n    x = Path()\n    x.read_text()"
    assert unverified(source, "Any.resolve", "Path.read_text") == ["Any.resolve", "Path.read_text"]

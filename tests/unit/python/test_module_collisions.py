"""同じプロジェクトの複数の名前の根でモジュール名が重なる場合（#292）。"""

from pathlib import Path

import pytest

from tansaku.entrypoints.composition import index


@pytest.mark.parametrize("name", ["app", "src"])
def test_両方の定義を残し同じファイルの中だけで結ぶ(tmp_path: Path, name: str) -> None:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "pyproject.toml").write_text(f'[project.scripts]\nstart = "{name}:run"\n')
    paths = {f"{name}.py", f"src/{name}.py"}
    for path in paths:
        (root / path).write_text("def helper(): pass\ndef run(): helper()\n")
    (root / "main.py").write_text(
        f"import {name}\nfrom {name} import run\ndef start(): {name}.run(); run()\n"
    )

    graph = index(root, tmp_path / "cache")
    modules = {n.path: n.id for n in graph.nodes if n.kind == "module"}
    assert modules == {
        f"{name}.py": f"{name}//{name}",
        f"src/{name}.py": f"src/{name}//{name}",
        "main.py": "main",
    }
    ids = {n.id: n.path for n in graph.nodes}
    assert ids["main.start"] == "main.py"
    for path in paths:
        mod = modules[path]
        assert ids[f"{mod}.run"] == ids[f"{mod}.helper"] == path
        assert [e.dst for e in graph.edges if e.src == f"{mod}.run" and e.kind == "calls"] == [
            f"{mod}.helper"
        ]
    ambiguous = [
        e for e in graph.edges if e.kind in ("imports", "calls") and e.src in ("main", "main.start")
    ]
    assert len(ambiguous) == 4
    assert all(e.status == "unresolved" and e.dst is None for e in ambiguous)
    assert {e.reason for e in ambiguous} == {"ambiguous_module"}
    assert not any(e.framework == "project_scripts" for e in graph.entry_points)
    assert graph == index(root)
    loaded = index(root, tmp_path / "cache")
    assert set(loaded.nodes) == set(graph.nodes)
    assert set(loaded.edges) == set(graph.edges)


def test_別プロジェクトの同名モジュールには影響しない(tmp_path: Path) -> None:
    for project in ("a", "b"):
        root = tmp_path / project
        root.mkdir()
        (root / "pyproject.toml").write_text("")
        (root / "app.py").write_text("def run(): pass\n")
        (root / "main.py").write_text("from app import run\nrun()\n")
    (tmp_path / "a/src").mkdir()
    (tmp_path / "a/src/app.py").write_text("def run(): pass\n")
    graph = index(tmp_path)
    assert {n.path for n in graph.nodes if n.name == "run"} == {
        "a/app.py",
        "a/src/app.py",
        "b/app.py",
    }
    assert {(e.src, e.dst) for e in graph.edges if e.kind == "calls"} == {
        ("a/main", None),
        ("b/main", "b/app.run"),
    }


def test_相対_import_は元のパッケージから探す(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("")
    for path in ("pkg", "src/pkg"):
        folder = tmp_path / path
        folder.mkdir(parents=True)
        (folder / "app.py").write_text("from .util import work\nwork()\n")
    (tmp_path / "pkg/util.py").write_text("def work(): pass\n")
    (tmp_path / "pkg/__init__.py").write_text("")
    (tmp_path / "main.py").write_text("import pkg\npkg.app.work()\n")
    graph = index(tmp_path)
    assert {(e.src, e.dst) for e in graph.edges if e.kind == "calls"} == {
        ("pkg/app//pkg.app", "pkg.util.work"),
        ("src/pkg/app//pkg.app", "pkg.util.work"),
        ("main", None),
    }

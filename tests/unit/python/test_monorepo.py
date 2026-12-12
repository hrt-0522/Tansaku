"""モノレポで、別のプロジェクトに同じ名前のモジュールがあっても、ぶつけずに結ぶ（#27・ADR 0025）。"""

from pathlib import Path

import pytest

from code_reading_assistant.domain.map import CodeMap, EdgeKind, EdgeStatus
from code_reading_assistant.entrypoints.composition import index

ROOT = Path(__file__).parents[2] / "fixtures" / "monorepo"


@pytest.fixture(scope="module")
def mono() -> CodeMap:
    return index(ROOT)  # 地図の決まり（id の重なりなど）に外れれば、ここで落ちる


def resolved(m: CodeMap, kind: EdgeKind) -> set[tuple[str, str | None]]:
    return {(e.src, e.dst) for e in m.edges if e.kind is kind and e.status is EdgeStatus.RESOLVED}


def test_ぶつかるプロジェクトのモジュールにはプロジェクトの場所を付ける(mono: CodeMap) -> None:
    ids = {n.id for n in mono.nodes}
    assert {"a/tests.test_x.test_f", "b/tests.test_x.test_g", "a/pkg_a.core.f"} <= ids


def test_ぶつからないプロジェクトの名前はそのまま(mono: CodeMap) -> None:
    ids = {n.id for n in mono.nodes}
    assert "pkg_c.core.h" in ids
    assert not any(i.startswith("c/") for i in ids)


def test_import_は同じプロジェクトのモジュールに結ぶ(mono: CodeMap) -> None:
    calls = resolved(mono, EdgeKind.CALLS)
    assert ("a/tests.test_x.test_f", "a/pkg_a.core.f") in calls
    assert ("b/tests.test_x.test_g", "b/pkg_b.core.g") in calls


def test_fixture_は同じプロジェクトの_conftest_に結ぶ(mono: CodeMap) -> None:
    deps = resolved(mono, EdgeKind.DEPENDS)
    assert ("a/tests.test_x.test_f", "a/tests.conftest.token") in deps
    assert ("b/tests.test_x.test_g", "b/tests.conftest.token") in deps


def test_project_scripts_もプロジェクトの場所で見つける(mono: CodeMap) -> None:
    scripts = {e.node_id for e in mono.entry_points if e.framework == "project_scripts"}
    assert scripts == {"a/pkg_a.core.main"}


def test_このリポジトリ自身を読める() -> None:
    m = index(Path(__file__).parents[3])
    assert m.nodes

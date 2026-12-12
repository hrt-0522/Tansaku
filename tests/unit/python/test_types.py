"""型注釈を使って、引数や戻り値の型から呼び出し先を結ぶ。"""

from pathlib import Path

import pytest

from code_reading_assistant.domain.map import CodeMap
from code_reading_assistant.entrypoints.composition import index

T = "typed_app"


@pytest.fixture(scope="module")
def typed() -> CodeMap:
    return index(Path(__file__).parents[2] / "fixtures" / "typed")


def _resolved(g: CodeMap, src: str, kind: str = "calls") -> set[str | None]:
    return {e.dst for e in g.edges if e.src == src and e.kind == kind and e.status == "resolved"}


def test_annotated_alias_param_and_return_annotation(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.api.read_user") == {
        f"{T}.models.Repo.get",
        f"{T}.models.User.display",
    }


def test_optional_and_union_none(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.api.helper") == {
        f"{T}.models.Repo.get",
        f"{T}.models.User.display",
    }


def test_with_as_binding(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.api.ctx") == {f"{T}.models.Repo", f"{T}.models.Repo.get"}


def test_depends_through_annotated_alias(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.api.read_user", "depends") == {f"{T}.deps.get_repo"}


def test_include_router_prefix(typed: CodeMap) -> None:
    assert {(e.method, e.path) for e in typed.entry_points} == {("GET", "/v1/users/{uid}")}


I = f"{T}.inherit"


def test_self_attribute_before_external_base(typed: CodeMap) -> None:
    # 外のクラスを継いでいても、self.router = Router() を先に見る
    assert _resolved(typed, f"{I}.App.go") == {f"{I}.Router.put"}


def test_super_calls(typed: CodeMap) -> None:
    assert _resolved(typed, f"{I}.Child.__init__") == {f"{I}.Base.__init__"}
    assert _resolved(typed, f"{I}.Child.hello") == {f"{I}.Base.hello"}
    ext = [e.raw for e in typed.edges if e.src == f"{I}.App.__init__" and e.status == "external"]
    assert ext == ["super().__init__", "super"]  # super() そのものも外の呼び出し


def test_literals_are_builtin_instances(typed: CodeMap) -> None:
    edges = [e for e in typed.edges if e.src == f"{T}.api.lits" and e.kind == "calls"]
    assert {(e.raw, e.status) for e in edges} == {
        ("xs.append", "external"),
        ("s.upper", "external"),
        ("d.get", "external"),
        ("n.sort", "external"),
    }


def test_class_body_annotations(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.fields.use") == {f"{T}.models.Repo.get"}
    ext = {e.raw for e in typed.edges if e.src == f"{T}.fields.use" and e.status == "external"}
    assert ext == {"c.name.upper"}


def test_annotated_self_attribute(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.fields.Holder.show") == {f"{T}.models.User.display"}


def test_loop_and_comprehension_variables(typed: CodeMap) -> None:
    assert _resolved(typed, f"{T}.loops.loop") == {
        f"{T}.models.User.display",
        f"{T}.models.Repo.get",
        f"{T}.loops.all_repos",
    }


P = f"{T}.poly"


def _calls(g: CodeMap, src: str) -> set[tuple[str | None, str, str | None]]:
    return {(e.dst, e.status, e.reason) for e in g.edges if e.src == src and e.kind == "calls"}


def test_protocol_implementations_are_candidates(typed: CodeMap) -> None:
    calls = _calls(typed, f"{P}.use")
    assert (f"{P}.Store.load", "resolved", None) in calls
    assert (f"{P}.MemStore.load", "candidate", "protocol") in calls
    assert not any(d == f"{P}.HalfStore.load" for d, _, _ in calls)  # save が無いので形が合わない


def test_overrides_are_candidates(typed: CodeMap) -> None:
    assert _calls(typed, f"{P}.Base.run") == {
        (f"{P}.Base.step", "resolved", None),
        (f"{P}.Fast.step", "candidate", "override"),
        (f"{P}.Faster.step", "candidate", "override"),
    }


def test_super_does_not_dispatch_to_overrides(typed: CodeMap) -> None:
    # super().step() は継いだ先の 1 つだけ。ほかのサブクラスの上書きは候補にしない
    calls = _calls(typed, f"{P}.Faster.step")
    assert {(d, st) for d, st, _ in calls if d} == {(f"{P}.Fast.step", "resolved")}


def test_class_passed_as_value_is_referenced(typed: CodeMap) -> None:
    refs = {(e.src, e.dst) for e in typed.edges if e.kind == "references"}
    assert (f"{P}.wire", f"{P}.Middleware") in refs
    deps = {(e.src, e.dst) for e in typed.edges if e.kind == "depends"}
    assert (f"{P}.Middleware", f"{P}.Middleware.__init__") in deps
    assert (f"{P}.Middleware", f"{P}.Middleware.__call__") in deps


def test_declared_param_type_survives_reassignment(typed: CodeMap) -> None:
    # `x = x or X()` のような書き直しでも、引数に書いた型を使う（mypy と同じ）
    assert _resolved(typed, f"{T}.loops.build") == {f"{T}.models.Repo", f"{T}.models.Repo.get"}
    assert all(e.status != "unresolved" for e in typed.edges if e.src == f"{T}.loops.build")

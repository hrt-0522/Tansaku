"""型注釈を使って、引数や戻り値の型から呼び出し先を結ぶ。"""

from pathlib import Path

import pytest

from graph_index_spike.application import index_repository

T = "typed_app"


@pytest.fixture(scope="module")
def typed():
    return index_repository(Path(__file__).parent / "fixtures_typed")


def _resolved(g, src, kind="calls"):
    return {e.dst for e in g.edges if e.src == src and e.kind == kind and e.status == "resolved"}


def test_annotated_alias_param_and_return_annotation(typed):
    assert _resolved(typed, f"{T}.api.read_user") == {
        f"{T}.models.Repo.get",
        f"{T}.models.User.display",
    }


def test_optional_and_union_none(typed):
    assert _resolved(typed, f"{T}.api.helper") == {
        f"{T}.models.Repo.get",
        f"{T}.models.User.display",
    }


def test_with_as_binding(typed):
    assert _resolved(typed, f"{T}.api.ctx") == {f"{T}.models.Repo", f"{T}.models.Repo.get"}


def test_depends_through_annotated_alias(typed):
    assert _resolved(typed, f"{T}.api.read_user", "depends") == {f"{T}.deps.get_repo"}


def test_include_router_prefix(typed):
    assert {(e.method, e.path) for e in typed.entry_points} == {("GET", "/v1/users/{uid}")}


I = f"{T}.inherit"


def test_self_attribute_before_external_base(typed):
    # 外のクラスを継いでいても、self.router = Router() を先に見る
    assert _resolved(typed, f"{I}.App.go") == {f"{I}.Router.put"}


def test_super_calls(typed):
    assert _resolved(typed, f"{I}.Child.__init__") == {f"{I}.Base.__init__"}
    assert _resolved(typed, f"{I}.Child.hello") == {f"{I}.Base.hello"}
    ext = [e.raw for e in typed.edges if e.src == f"{I}.App.__init__" and e.status == "external"]
    assert ext == ["super().__init__", "super"]  # super() そのものも外の呼び出し


def test_literals_are_builtin_instances(typed):
    edges = [e for e in typed.edges if e.src == f"{T}.api.lits" and e.kind == "calls"]
    assert {(e.raw, e.status) for e in edges} == {
        ("xs.append", "external"),
        ("s.upper", "external"),
        ("d.get", "external"),
        ("n.sort", "external"),
    }


def test_class_body_annotations(typed):
    assert _resolved(typed, f"{T}.fields.use") == {f"{T}.models.Repo.get"}
    ext = {e.raw for e in typed.edges if e.src == f"{T}.fields.use" and e.status == "external"}
    assert ext == {"c.name.upper"}


def test_annotated_self_attribute(typed):
    assert _resolved(typed, f"{T}.fields.Holder.show") == {f"{T}.models.User.display"}


def test_loop_and_comprehension_variables(typed):
    assert _resolved(typed, f"{T}.loops.loop") == {
        f"{T}.models.User.display",
        f"{T}.models.Repo.get",
        f"{T}.loops.all_repos",
    }

from pathlib import Path

from tansaku.adapters.parsing.repository import RepositoryParser
from tansaku.application.usecases.indexing import index_repository
from tansaku.domain.map import EdgeKind, EdgeStatus


def test_go_同名や動的な呼び先を推測しない(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_text("""package lib
type A struct{}
type B struct{}
func (a A) Run() {}
func (b *B) Run() {}
func helper() {}
func main() {}
func F(a A, b *B, x any, helper func()) {
    a.Run()
    b.Run()
    x.Run()
    helper()
    other()
    dup()
}
func dup() {}
""")
    (tmp_path / "b.go").write_text("package lib\nfunc dup() {}\n")
    (tmp_path / "other.go").write_text("package second\nfunc other() {}\n")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert [e.status for e in calls] == [EdgeStatus.RESOLVED] * 2 + [EdgeStatus.UNRESOLVED] * 4
    assert calls[0].dst and calls[0].dst.endswith(".A.Run")
    assert calls[1].dst and calls[1].dst.endswith(".B.Run")
    assert all(e.reason for e in calls[2:])
    assert not any(ep.kind == "main" for ep in m.entry_points)


def test_go_ブロック外とテスト専用の定義は使わない(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module example.org/demo\n")
    (tmp_path / "a.go").write_text("""package main
import "example.org/demo/missing"
type S struct{}
func (s S) Run() {}
func main() {
    if ok { v := S{}; v.Run() }
    v.Run()
    onlyTest()
    missing.Run()
}
""")
    (tmp_path / "a_test.go").write_text("package main\nfunc onlyTest() {}\n")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert [e.status for e in calls] == [EdgeStatus.RESOLVED] + [EdgeStatus.UNRESOLVED] * 3


def test_go_起動関数の形と同名の初期化(tmp_path: Path) -> None:
    (tmp_path / "main.go").write_text("""package main
func main(x int) {}
func init() {}
func init() {}
func init(x int) {}
""")
    m = index_repository(tmp_path, RepositoryParser(), [])
    assert [e.kind for e in m.entry_points] == ["init", "init"]
    assert len({e.node_id for e in m.entry_points}) == 2

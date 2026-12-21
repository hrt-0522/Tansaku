from pathlib import Path

from tansaku.adapters.parsing.repository import RepositoryParser
from tansaku.application.usecases.indexing import index_repository
from tansaku.domain.map import EdgeKind, EdgeStatus


def test_rust_型とスコープが曖昧なら結ばない(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
struct A;
struct B;
impl A { fn run(&self) {} }
impl B { fn run(&self) {} }
fn helper() {}
fn main() {}
pub fn start(a: &A, x: &dyn Service, helper: fn()) {
    a.run();
    x.run();
    helper();
    missing();
    log!(helper());
    { let b: B = B; b.run(); }
    b.run();
}
""")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert [e.raw for e in calls] == [
        "a.run",
        "x.run",
        "helper",
        "missing",
        "log!",
        "b.run",
        "b.run",
    ]
    assert calls[0].dst and calls[0].dst.endswith(".A.run")
    assert calls[5].dst and calls[5].dst.endswith(".B.run")
    for i in (1, 2, 3, 4, 6):
        assert calls[i].status == EdgeStatus.UNRESOLVED and calls[i].reason
    assert not any(e.kind == "main" for e in m.entry_points)


def test_rust_別クレートと重複を除く(tmp_path: Path) -> None:
    for name in ("one", "two"):
        root = tmp_path / name
        root.mkdir()
        (root / "main.rs").write_text(
            "mod task; fn main() { task::run(); dup(); } fn dup() {} fn dup() {}"
        )
        (root / "task.rs").write_text("pub fn run() {}")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert len(calls) == 4
    assert all(e.dst and e.src.split("/")[0] == e.dst.split("/")[0] for e in calls[::2])
    assert all(e.status == EdgeStatus.UNRESOLVED for e in calls[1::2])


def test_rust_戻り型がSelfの関連関数とトレイトと変数の隠蔽(tmp_path: Path) -> None:
    (tmp_path / "main.rs").write_text("""
struct Job;
impl Job {
    fn new() -> Self { Self }
    fn run(&self) { self.save(); }
    fn save(&self) {}
}
impl Task for Job { fn execute(&self) {} }
fn main() {
    let job = Job::new();
    job.run();
    job.execute();
    for job in jobs { job.run(); }
    Job::new().save();
}
""")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert [e.dst.split(".")[-1] if e.dst else None for e in calls] == [
        "save",
        "new",
        "run",
        None,
        None,
        "save",
        "new",
    ]
    assert any(n.id.endswith("Task::Job.execute") for n in m.nodes)


def test_rust_複数行のメソッドは名前の行を使い引数を地図に残さない(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""struct A;
impl A {
    fn new(s: &str) -> Self { Self }
    fn run(&self) {}
}
pub fn entry() {
    A::new("argument")
        .run();
}
""")
    m = index_repository(tmp_path, RepositoryParser(), [])
    calls = [e for e in m.edges if e.kind == EdgeKind.CALLS]
    assert [(e.raw, e.line) for e in calls] == [("run", 8), ("A::new", 7)]
    assert all(e.dst for e in calls)

from pathlib import Path

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases.code import inside, outline
from tansaku.application.usecases.course import course
from tansaku.application.usecases.narrator import chapter_pack
from tansaku.domain.map import EdgeStatus, check_map
from tansaku.entrypoints.composition import index


def test_rust_混在と章と移動(tmp_path: Path) -> None:
    (tmp_path / "main.rs").write_text("""mod service;
use crate::service::start as begin;
fn main() { begin(); }
#[test]
fn smoke() { service::start(); }
""")
    (tmp_path / "service").mkdir()
    (tmp_path / "service/mod.rs").write_text("""mod worker;
pub fn start() { worker::Job::start(); }
fn save() {}
""")
    (tmp_path / "service/worker.rs").write_text("""pub struct Job {}
impl Job {
    pub fn start() {
        let job = Self {};
        job.run(1);
    }
    fn run(&self, n: i32) {
        if n > 0 {
            inner::finish();
            return;
        }
    }
}
mod inner { pub fn finish() { super::super::save(); } }
""")
    for ext, code in {
        "go": "package lib\nfunc save() {}",
        "py": "def save(): pass",
        "ts": "export function save() {}",
    }.items():
        (tmp_path / f"main.{ext}").write_text(code)
    m = index(tmp_path)
    assert not check_map(m)
    assert len({n.path for n in m.nodes}) == 6
    entries = [e for e in m.entry_points if e.framework == "rust"]
    assert {"main", "test", "export", "method"} <= {e.kind for e in entries}
    call = outline(m, "service/mod.rs")["calls"][0]
    assert (call["dst_file"], call["dst_line"]) == ("service/worker.rs", 3)
    reader = TreeSitterScopeReader()

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    main = next(e.node_id for e in entries if e.kind == "main")
    ch = next(c for c in course(m).chapters if c.steps and c.steps[0].node_id == main)
    assert [s.node_id.split(".")[-1] for s in ch.steps] == [
        "main",
        "start",
        "start",
        "run",
        "finish",
        "save",
    ]
    detail = inside(m, ch.steps[3].node_id, read, reader)
    assert detail["params"][-1]["name"] == "n"
    assert detail["returns"] == [10]
    pack = chapter_pack(ch, read, reader, code_map=m)
    assert "inner::finish()" in pack["steps"][3]["source"]
    assert pack["steps"][4]["branch"].startswith("if")
    assert all("source" not in s for s in chapter_pack(ch, None, reader)["steps"])


def test_rust_壊れたモジュールと生成物とキャッシュ(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "target").mkdir(parents=True)
    (root / "target/generated.rs").write_text("pub fn generated() {}")
    (root / "main.rs").write_text(
        'mod util; fn main() { util::run(); include!("target/generated.rs"); }'
    )
    (root / "util.rs").write_text("// broken\npub fn run( {")
    cache = tmp_path / "cache"
    m = index(root, cache)
    assert {n.path for n in m.nodes} == {"main.rs", "util.rs"}
    assert any(e.reason == "syntax_error" and e.line == 2 for e in m.edges)
    assert any(e.raw == "util::run" and e.status == EdgeStatus.UNRESOLVED for e in m.edges)
    assert index(root, cache) == m
    (root / "util.rs").write_text("pub fn run() {}")
    assert any(e.raw == "util::run" and e.dst for e in index(root, cache).edges)

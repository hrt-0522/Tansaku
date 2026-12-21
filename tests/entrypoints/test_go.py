from pathlib import Path

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.usecases.code import inside, outline
from tansaku.application.usecases.course import course
from tansaku.application.usecases.narrator import chapter_pack
from tansaku.domain.map import EdgeStatus, check_map
from tansaku.entrypoints.composition import index


def test_go_混在と章と移動(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module example.org/demo\n")
    (tmp_path / "main.go").write_text("""package main
import svc "example.org/demo/lib"
func main() { svc.Start() }
""")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/start.go").write_text("""package service
type Server struct{}
func Start() {
    s := &Server{}
    s.Run(1)
}
""")
    (tmp_path / "lib/run.go").write_text("""package service
import "fmt"
func (s *Server) Run(x int) {
    if x > 0 {
        s.save()
        return
    }
}
func (s Server) save() { helper() }
func init() { fmt.Println("init") }
""")
    (tmp_path / "lib/util.go").write_text("package service\nfunc helper() {}\n")
    (tmp_path / "lib/util.py").write_text("def helper(): pass")
    (tmp_path / "lib/util.ts").write_text("export function helper() {}")
    m = index(tmp_path)
    assert not check_map(m)
    assert {"main", "init", "method", "export"} <= {
        e.kind for e in m.entry_points if e.framework == "go"
    }
    assert any(e.raw == "fmt.Println" and e.status == EdgeStatus.EXTERNAL for e in m.edges)
    assert outline(m, "lib/run.go")["calls"][1]["dst_file"] == "lib/util.go"
    call = outline(m, "lib/start.go")["calls"][0]
    assert (call["dst_file"], call["dst_line"]) == ("lib/run.go", 3)
    reader = TreeSitterScopeReader()

    def read(path: str) -> str:
        return (tmp_path / path).read_text()

    detail = inside(m, call["dst"], read, reader)
    assert detail["params"][0]["name"] == "x"
    assert detail["returns"] == [6]
    main = next(e.node_id for e in m.entry_points if e.kind == "main")
    ch = next(c for c in course(m).chapters if c.steps and c.steps[0].node_id == main)
    assert [s.node_id.split(".")[-1] for s in ch.steps] == [
        "main",
        "Start",
        "Run",
        "save",
        "helper",
    ]
    pack = chapter_pack(ch, read, reader, code_map=m)
    assert "s.save()" in pack["steps"][2]["source"]
    assert pack["steps"][3]["branch"].startswith("if")
    assert all("source" not in s for s in chapter_pack(ch, None, reader)["steps"])


def test_go_実行せず壊れたファイルを隔離し指紋を更新(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    cache = tmp_path / "cache"
    marker = tmp_path / "executed"
    (root / "broken.go").write_text("package main\nfunc Bad( {")
    (root / "main.go").write_text(f"""package main
import "os"
//go:generate touch {marker}
func main() {{ os.Create("{marker}"); Bad() }}
""")
    (root / "vendor").mkdir()
    (root / "vendor/dep.go").write_text("package dep\nfunc Run() {}")
    m = index(root, cache)
    assert {n.path for n in m.nodes} == {"broken.go", "main.go"}
    assert any(e.reason == "syntax_error" and e.line == 2 for e in m.edges)
    assert any(e.raw == "Bad" and e.status == EdgeStatus.UNRESOLVED for e in m.edges)
    assert index(root, cache) == m
    (root / "broken.go").write_text("package main\nfunc Bad() {}")
    assert any(e.raw == "Bad" and e.dst for e in index(root, cache).edges)
    assert not marker.exists()


def test_go_modだけの変更と既定のパッケージ名(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "lib").mkdir(parents=True)
    cache = tmp_path / "cache"
    (root / "main.go").write_text("""package main
import "example.org/demo/lib"
func main() {
    go service.Start()
    defer service.stop()
}
""")
    (root / "lib/api.go").write_text("package service\nfunc Start() {}\nfunc stop() {}\n")
    mod = root / "go.mod"
    mod.write_text("module example.org/demo\n")
    calls = outline(index(root, cache), "main.go")["calls"]
    assert [c["status"] for c in calls] == ["resolved", "unresolved"]
    mod.write_text("module example.org/new\n")
    assert not any(c["dst"] for c in outline(index(root, cache), "main.go")["calls"])

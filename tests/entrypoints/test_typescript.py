"""TypeScript から共通の地図、ソース、解説まで。"""

from pathlib import Path

from tansaku.application.usecases.code import outline
from tansaku.application.usecases.course import course
from tansaku.domain.map import EdgeKind, EdgeStatus, check_map
from tansaku.entrypoints.composition import index


def test_mixed(tmp_path: Path) -> None:
    (tmp_path / "lib.py").write_text("def run(): pass\n")
    (tmp_path / "lib.ts").write_text("export const run = () => 1;")
    (tmp_path / "other.ts").write_text("export function run() {}")
    (tmp_path / "app.tsx").write_text(
        "import { run as go } from './lib';\n"
        "class View { render() { return <div>{go()}</div> } }\n"
        "export default function App() { return new View().render() }"
    )
    m = index(tmp_path)
    assert not check_map(m)
    assert any(n.id == "lib.run" for n in m.nodes)
    calls = outline(m, "app.tsx")["calls"]
    assert [(c["line"], c["dst_file"], c["dst_line"]) for c in calls if c["raw"] == "go"] == [
        (2, "lib.ts", 1)
    ]
    assert any(e.kind == EdgeKind.IMPORTS and e.dst for e in m.edges)
    assert any(ep.node_id.endswith(".App") for ep in m.entry_points)
    assert any(
        {"App", "render", "run"} <= {s.node_id.rsplit(".", 1)[-1] for s in ch.steps}
        for ch in course(m).chapters
    )


def test_cache_and_failures(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "broken.ts").write_text("function ( {")
    (root / "types.d.ts").write_text("declare function run(): void;")
    (root / "node_modules").mkdir()
    (root / "node_modules/dependency.ts").write_text("export function run() {}")
    (root / "main.ts").write_text("import {run} from './missing'; function main(){run()} main()")
    cache = tmp_path / "cache"
    m = index(root, cache)
    assert {n.path for n in m.nodes} == {"main.ts", "broken.ts"}
    assert any(e.reason == "syntax_error" for e in m.edges)
    assert any(e.kind == EdgeKind.CALLS and e.status == EdgeStatus.UNRESOLVED for e in m.edges)
    assert index(root, cache) == m
    (root / "main.ts").write_text("export function changed() {}")
    assert any(n.name == "changed" for n in index(root, cache).nodes)


def test_scope_and_chapter(tmp_path: Path) -> None:
    from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
    from tansaku.application.usecases.code import inside
    from tansaku.application.usecases.course import chapter_outline

    src = """export class View {
  render(x: number) {
    if (x) return this.show();
    return null;
  }
  private show() { return 1; }
}
"""
    (tmp_path / "view.ts").write_text(src)
    m = index(tmp_path)
    reader = TreeSitterScopeReader()
    method = next(n for n in m.nodes if n.name == "render")
    detail = inside(m, method.id, lambda _: src, reader)
    assert detail["params"][0]["name"] == "x"
    assert detail["returns"] == [3, 4]
    assert not any(ep.node_id.endswith(".show") for ep in m.entry_points)
    ch = next(c for c in course(m).chapters if c.steps and c.steps[0].node_id == method.id)
    steps = chapter_outline(ch, lambda _: src, reader)
    assert steps[1]["branch"]["kind"] == "if"
    from tansaku.application.usecases.narrator import chapter_pack

    pack = chapter_pack(ch, lambda _: src, reader, code_map=m)
    assert "return this.show()" in pack["steps"][0]["source"]
    assert pack["steps"][1]["branch"].startswith("if")
    assert all("source" not in s for s in chapter_pack(ch, None, reader)["steps"])


def test_imports_and_no_execution(tmp_path: Path) -> None:
    marker = tmp_path / "executed"
    effect = f"require('node:fs').writeFileSync('{marker}', 'bad')"
    (tmp_path / "package.json").write_text('{"scripts":{"prepare":"touch executed"}}')
    (tmp_path / "tsconfig.json").write_text("invalid")
    (tmp_path / "vite.config.js").write_text(effect)
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/index.tsx").write_text(
        "export default function Card() { return <span/> }\nexport class Service { run() {} }"
    )
    (tmp_path / "main.tsx").write_text(
        "import Card, {Service as S} from './ui';\n"
        "import * as view from './ui'; import env from 'outside';\n"
        "export function main(){const s = new S(); s.run(); env(); return <Card/>}\n"
        "function shadow(Card: Function) {Card()}\n"
        "view.default(); main();\n" + effect
    )
    m = index(tmp_path)
    assert not marker.exists()
    calls = {e.raw: e for e in m.edges if e.kind == EdgeKind.CALLS}
    assert calls["s.run"].dst == "ts:ui/index.tsx.Service.run"
    assert calls["view.default"].dst == "ts:ui/index.tsx.Card"
    assert calls["env"].status == EdgeStatus.EXTERNAL
    assert [(e.line, e.status) for e in m.edges if e.raw == "Card"] == [
        (3, EdgeStatus.RESOLVED),
        (4, EdgeStatus.UNRESOLVED),
    ]
    assert {"main", "script", "method", "export"} <= {ep.kind for ep in m.entry_points}


def test_same_name_is_not_a_fallback(tmp_path: Path) -> None:
    for file in ("lib.ts", "lib.tsx"):
        (tmp_path / file).write_text("export function run() {}")
    (tmp_path / "main.ts").write_text(
        "import {run} from './lib';\n"
        "function main(){run(); obj.run();}\n"
        "function another(){ const run = () => 2; run() }"
    )
    calls = outline(index(tmp_path), "main.ts")["calls"]
    assert [c["status"] for c in calls] == ["unresolved", "unresolved", "resolved"]
    assert calls[-1]["dst"].endswith(".another.run")


def test_module_names_and_parameters(tmp_path: Path) -> None:
    (tmp_path / "app.ts").write_text("export function ts(){}; const f = ts => ts()")
    (tmp_path / "app.ts.ts").write_text("export function ts(){}")
    m = index(tmp_path)
    assert not check_map(m)
    assert outline(m, "app.ts")["calls"][0]["status"] == "unresolved"

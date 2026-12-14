"""CLI：手元のフォルダか Git の URL から地図を作り、数・入口・流れ・届かない関数・読み方のロードマップを出す。

取り込み元は Tansaku のワークスペースにコピーしてから読む（ADR 0041）。対象のコードは動かさない。
LLM は使わない。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.application.ports import FetchFailed, GitUnavailable, RepoTooLarge, StoreBusy
from tansaku.application.usecases.audit import unreachable_functions
from tansaku.application.usecases.flow import flow
from tansaku.application.usecases.operations import (
    course_chapter_view,
    course_view,
    roadmap_view,
)
from tansaku.application.usecases.roadmap import roadmap
from tansaku.domain.intake import SourceRejected, classify_source
from tansaku.domain.map import CodeMap, EdgeKind
from tansaku.entrypoints.composition import (
    data_dir,
    index_workspace,
    open_source,
    workspaces_dir,
)


def _print(data: Any, as_json: bool, lines: list[str]) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("\n".join(lines))


def _map(m: CodeMap, as_json: bool) -> int:
    nodes = dict(sorted(Counter(str(n.kind) for n in m.nodes).items()))
    calls = dict(
        sorted(Counter(str(e.status) for e in m.edges if e.kind is EdgeKind.CALLS).items())
    )
    unreached = len(unreachable_functions(m))
    data = {
        "nodes": nodes,
        "calls": calls,
        "entry_points": len(m.entry_points),
        "unreached_functions": unreached,
    }
    lines = [
        "点：" + "・".join(f"{k} {v}" for k, v in nodes.items()),
        "呼び出し：" + "・".join(f"{k} {v}" for k, v in calls.items()),
        f"入口：{len(m.entry_points)}",
        f"どの入口からも届かない関数：{unreached}",
    ]
    _print(data, as_json, lines)
    return 0


def _entries(m: CodeMap, as_json: bool) -> int:
    eps = sorted(m.entry_points, key=lambda e: (e.framework, e.kind, e.path or "", e.node_id))
    data = [e.__dict__ for e in eps]
    lines = [
        " ".join(x for x in (e.framework, e.kind, e.method, e.path) if x) + f"  {e.node_id}"
        for e in eps
    ]
    _print(data, as_json, lines)
    return 0


def _flow(m: CodeMap, entry: str, depth: int | None, as_json: bool) -> int:
    try:
        rows = flow(m, entry, max_depth=depth)
    except KeyError:
        print(f"入口の点が地図に無い：{entry}")
        return 2
    data = [
        {
            "depth": r.depth,
            "src": r.edge.src,
            "dst": r.edge.dst,
            "kind": str(r.edge.kind),
            "status": str(r.edge.status),
            "reason": r.edge.reason,
            "raw": r.edge.raw,
            "line": r.edge.line,
            "origin": str(r.edge.origin),
        }
        for r in rows
    ]
    lines = []
    for r in rows:
        e = r.edge
        target = e.dst or f"「{e.raw}」"
        mark = (
            ""
            if str(e.status) == "resolved"
            else f" [{e.status}{' ' + e.reason if e.reason else ''}]"
        )
        lines.append(f"{'  ' * (r.depth - 1)}{e.src} -{e.kind}-> {target}{mark}  (行 {e.line})")
    _print(data, as_json, lines)
    return 0


def _unreachable(m: CodeMap, as_json: bool) -> int:
    items = unreachable_functions(m)
    _print([u.__dict__ for u in items], as_json, [f"{u.node_id}  ({u.hint})" for u in items])
    return 0


def _roadmap(m: CodeMap, as_json: bool) -> int:
    r = roadmap(m)
    data = roadmap_view(m)
    lines = [
        f"関数 {r.functions}・入口から届く {r.reachable}・代表の入口で覆う {r.covered}",
    ]
    for s in r.steps:
        lines += ["", f"{s.order}. {s.title}", f"   なぜ：{s.why}", f"   どう：{s.how}"]
        lines += [f"   {i.order}) {i.label}" for i in s.items]
        if s.omitted:
            lines.append(f"   ほか {s.omitted} 件")
    _print(data, as_json, lines)
    return 0


_STATUS = {
    "explain": "",
    "explained": "  → 説明済み",
    "shared": "  → 共通の部品",
    "repeat": "  → 戻る",
}


def outline_lines(step: dict[str, Any], pad: str) -> list[str]:
    """分かれ道と出口を、元のコードの行の順に、字下げどおりに（Issue #200）。出口には ↩ を付ける。"""
    rows = [(b["line"], b["depth"], b["label"]) for b in step.get("blocks", [])]
    rows += [(x["line"], x.get("depth", 0), f"↩ {x['text']}") for x in step.get("exits", [])]
    return [f"{pad}   {line:>3}  {'  ' * depth}{text}" for line, depth, text in sorted(rows)]


def _course(m: CodeMap, root: Path, chapter: str | None, as_json: bool) -> int:
    if chapter is not None:
        try:
            ch = course_chapter_view(
                m,
                chapter,
                lambda rel: (root / rel).read_text(encoding="utf-8"),
                TreeSitterScopeReader(),
            )
        except KeyError:
            print(f"教科書に無い章：{chapter}", file=sys.stderr)
            return 2
        lines = [f"{ch['order']}. {ch['title']}"]
        for s in ch["steps"]:
            ref = f"（{s['ref']}）" if s["ref"] and s["status"] != "explain" else ""
            mark = _STATUS.get(s["status"], s["status"]) + ref
            pad = "  " * s["depth"]
            where = f"  〔{s['branch']['label']}〕" if s.get("branch") else ""
            lines.append(f"{pad}{s['order']}) {s['node_id']}  {s['file']}:{s['line']}{mark}{where}")
            lines += outline_lines(s, pad)
        lines += [f"  {i['order']}) {i['label']}  {i['node_id']}" for i in ch["items"]]
        _print(ch, as_json, lines)
        return 0
    data = course_view(m)
    lines = [
        f"関数 {data['functions']}・入口から届く {data['reachable']}・教科書で説明する {data['explained']}",
    ]
    lines += [
        f"{c['order']}. [{c['id']}] {c['title']}（{c['steps']} ステップ）" for c in data["chapters"]
    ]
    if data["unexplained"]:
        lines.append(f"説明していない関数 {len(data['unexplained'])}")
    _print(data, as_json, lines)
    return 0


def _cache_dir(args: argparse.Namespace) -> Path | None:
    """データの置き場（ADR 0043）。--no-cache なら残さない。"""
    if args.no_cache:
        return None
    return data_dir(args.data_dir)


def _serve(args: argparse.Namespace) -> int:
    """127.0.0.1 だけで待つ（ほかの機械から地図を読ませない）。"""
    import uvicorn

    from tansaku.entrypoints.server.app import create_app

    static = Path(__file__).parents[1] / "server" / "web"
    uvicorn.run(create_app(_cache_dir(args), static), host="127.0.0.1", port=args.port)
    return 0


def _engine(args: argparse.Namespace) -> int:
    """Desktop が子として起こす Engine（ADR 0056）。番号は空いているものを取る。"""
    from tansaku.entrypoints.engine import run as engine_run

    static = Path(__file__).parents[1] / "server" / "web"
    code = engine_run.run_engine(
        data_dir(args.data_dir),
        static,
        stdout=sys.stdout,
        stdin=sys.stdin,
        watch_stdin=args.watch_stdin,
        port=args.port,
    )
    engine_run.exit_now(code)
    return code


def _token(host: str) -> str | None:
    """非公開のリポジトリの鍵：画面で入れたもの（OS のキーチェーン）。無ければ None。"""
    from tansaku.adapters.secrets.keyring_store import KeyringCredentialStore
    from tansaku.application.usecases.credentials import git_token

    return git_token(KeyringCredentialStore(), host)


def _with_map(args: argparse.Namespace, use: Callable[[CodeMap, Path], int]) -> int:
    """取り込み元をワークスペースに用意して地図を作り、use に渡す。だめなら理由を stderr に出して 2。

    残さない（--no-cache）ときは、use が終わってから作業フォルダを消す（explain はソースを読む）。
    """
    cache = _cache_dir(args)
    work = workspaces_dir(cache)
    try:
        spec = classify_source(args.path, args.ref)
        ws = open_source(spec, work, _token)
        m = index_workspace(ws, cache)
    except FileNotFoundError:
        print(f"フォルダが無い：{args.path}", file=sys.stderr)
        return 2
    except (SourceRejected, FetchFailed, RepoTooLarge, GitUnavailable, StoreBusy) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    else:
        return use(m, ws.root)
    finally:
        if cache is None:
            shutil.rmtree(work, ignore_errors=True)


async def explain_eval(
    m: CodeMap,
    read: Any,
    model: Any,
    creds: Any,
    *,
    runs: int = 2,
    allow: bool = True,
    max_modules: int | None = None,
) -> dict[str, Any]:
    """同じ地図で runs 回、置き場を空にして解説を作り、ブレと地図との食い違いを数える（ADR 0044）。"""
    from tansaku.adapters.store.memory import MemoryInsightStore
    from tansaku.application.usecases import insight as uc
    from tansaku.domain import insight as d

    limit = max_modules if max_modules is not None else uc.MAX_MODULES
    out: list[dict[str, Any]] = []
    made: list[dict[str, d.ModuleInsight]] = []
    first: dict[str, Any] = {}
    for _ in range(runs):
        store = MemoryInsightStore()
        store.set_consent("eval", allow)
        v = await uc.build(m, model, store, creds, repo="eval", read=read, max_modules=limit)
        if not out:
            first = {k: v[k] for k in ("overview", "modules", "features")}
        mods = {k: d.module_from_json(x) for k, x in v["modules"].items()}
        made.append(mods)
        out.append(
            {
                "modules": len(mods),
                "planned": v["progress"]["total"] - 1,
                "overview": v["overview"] is not None,
                "features": len(v["features"]),
                "dropped": v["dropped"],
                "unverified": sum(len(x.unverified) for x in mods.values()),
                "layers_by_llm": sum(1 for x in mods.values() if x.layer),
            }
        )
    pairs = [d.stability(made[0], x) for x in made[1:]]
    stability: Any = pairs[0] if len(pairs) == 1 else pairs
    # 読みやすさを人が見られるよう、1 回目の解説の文も出す
    return {"runs": out, "stability": stability, "first_run": first}


def _explain(m: CodeMap, root: Path, args: argparse.Namespace) -> int:
    """本物の LLM で解説を作って評価する。CI では走らせない（ADR 0019）。"""
    import asyncio

    from tansaku.adapters.llm.agent_sdk import AgentSdkArchitectModel
    from tansaku.adapters.secrets.keyring_store import KeyringCredentialStore
    from tansaku.adapters.source.local import LocalSourceFiles
    from tansaku.application.usecases.credentials import NoCredential

    files = LocalSourceFiles()
    try:
        got = asyncio.run(
            explain_eval(
                m,
                lambda rel: files.read_text(root, rel),
                AgentSdkArchitectModel(),
                KeyringCredentialStore(),
                runs=args.runs,
                allow=not args.map_only,
                max_modules=args.max_modules,
            )
        )
    except NoCredential as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(got, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tansaku", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in [
        ("map", "地図の数"),
        ("entries", "入口の一覧"),
        ("flow", "入口からの流れ"),
        ("unreachable", "どの入口からも届かない関数"),
        ("roadmap", "読み方のロードマップ"),
        ("course", "ロードマップの教科書（章とステップ）"),
        ("explain", "本物の LLM で解説を作り、ブレを測る（評価用）"),
    ]:
        p = sub.add_parser(name, help=text)
        p.add_argument("path", help="手元のフォルダか Git の URL（https://・ssh://・git@）")
        if name == "flow":
            p.add_argument("entry")
            p.add_argument("--depth", type=int, default=None)
        if name == "course":
            p.add_argument("--chapter", default=None, help="章の id（例 f1）。無ければ章の一覧")
        if name == "explain":
            p.add_argument("--runs", type=int, default=2)
            p.add_argument("--map-only", action="store_true", help="ソースを送らず地図だけで作る")
            p.add_argument("--max-modules", type=int, default=None)
        p.add_argument("--ref", default=None, help="Git のブランチ・タグ・コミット")
        p.add_argument("--json", action="store_true")
        p.add_argument(
            "--data-dir",
            "--cache-dir",
            dest="data_dir",
            default=None,
            help="データの置き場（既定：TANSAKU_DATA_DIR か、リポジトリの data/）",
        )
        p.add_argument("--no-cache", action="store_true", help="地図を残さず毎回作る")
    serve = sub.add_parser("serve", help="サーバー（API と Web の画面）を立てる")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument(
        "--data-dir",
        "--cache-dir",
        dest="data_dir",
        default=None,
        help="データの置き場（既定：TANSAKU_DATA_DIR か、リポジトリの data/）",
    )
    serve.add_argument("--no-cache", action="store_true", help="地図を残さず毎回作る")
    engine = sub.add_parser(
        "engine", help="Desktop・CLI・MCP が使う Engine を立てる（空いている番号と合い言葉）"
    )
    engine.add_argument("--port", type=int, default=0, help="既定：空いている番号")
    engine.add_argument(
        "--data-dir",
        dest="data_dir",
        default=None,
        help="データの置き場（既定：TANSAKU_DATA_DIR か、リポジトリの data/）",
    )
    engine.add_argument(
        "--watch-stdin",
        action="store_true",
        help="標準入力が閉じたら止まる（Desktop から起こすとき）",
    )
    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    if args.command == "engine":
        return _engine(args)
    return _with_map(args, lambda m, root: _run(args, m, root))


def _run(args: argparse.Namespace, m: CodeMap, root: Path) -> int:
    if args.command == "explain":
        return _explain(m, root, args)
    if args.command == "map":
        return _map(m, args.json)
    if args.command == "entries":
        return _entries(m, args.json)
    if args.command == "flow":
        return _flow(m, args.entry, args.depth, args.json)
    if args.command == "roadmap":
        return _roadmap(m, args.json)
    if args.command == "course":
        return _course(m, root, args.chapter, args.json)
    return _unreachable(m, args.json)


if __name__ == "__main__":
    sys.exit(main())

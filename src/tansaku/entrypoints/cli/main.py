"""CLI：手元のフォルダから地図を作り、数・入口・流れ・届かない関数・読み方のロードマップを出す。

対象のコードは動かさない（読むだけ）。LLM は使わない。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from tansaku.application.usecases.audit import unreachable_functions
from tansaku.application.usecases.flow import flow
from tansaku.application.usecases.operations import roadmap_view
from tansaku.application.usecases.roadmap import roadmap
from tansaku.domain.map import CodeMap, EdgeKind
from tansaku.entrypoints.composition import index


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


def default_cache_dir() -> Path:
    """既定の地図の置き場：TANSAKU_CACHE_DIR か ~/.cache/tansaku。"""
    env = os.environ.get("TANSAKU_CACHE_DIR")
    return Path(env) if env else Path.home() / ".cache" / "tansaku"


def _cache_dir(args: argparse.Namespace) -> Path | None:
    """地図の置き場。--no-cache なら残さない。"""
    if args.no_cache:
        return None
    if args.cache_dir is not None:
        return Path(args.cache_dir)
    return default_cache_dir()


def _serve(args: argparse.Namespace) -> int:
    """127.0.0.1 だけで待つ（ほかの機械から地図を読ませない）。"""
    import uvicorn

    from tansaku.entrypoints.server.app import create_app

    static = Path(__file__).parents[1] / "server" / "web"
    uvicorn.run(create_app(_cache_dir(args), static), host="127.0.0.1", port=args.port)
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
    ]:
        p = sub.add_parser(name, help=text)
        p.add_argument("path", type=Path)
        if name == "flow":
            p.add_argument("entry")
            p.add_argument("--depth", type=int, default=None)
        p.add_argument("--json", action="store_true")
        p.add_argument("--cache-dir", default=None, help="地図を残す場所")
        p.add_argument("--no-cache", action="store_true", help="地図を残さず毎回作る")
    serve = sub.add_parser("serve", help="サーバー（API と Web の画面）を立てる")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--cache-dir", default=None, help="地図を残す場所")
    serve.add_argument("--no-cache", action="store_true", help="地図を残さず毎回作る")
    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    m = index(args.path, _cache_dir(args))
    if args.command == "map":
        return _map(m, args.json)
    if args.command == "entries":
        return _entries(m, args.json)
    if args.command == "flow":
        return _flow(m, args.entry, args.depth, args.json)
    if args.command == "roadmap":
        return _roadmap(m, args.json)
    return _unreachable(m, args.json)


if __name__ == "__main__":
    sys.exit(main())

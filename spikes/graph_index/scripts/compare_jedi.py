"""正しさの目安：呼び出し 1 つずつを Jedi の goto と比べる（スパイクの計測用。CI では動かさない）。

使い方: uv run python scripts/compare_jedi.py <リポジトリ> [--sample N]

- 一致：こちらの結び先と Jedi の定義の場所（ファイルと行）が同じ
- 不一致：どちらも中の定義を指すが、違う
- 取りこぼし：こちらは外・結べないとしたが、Jedi は中の定義を見つけた（抜けの恐れ）
- Jedi だけ分からない：こちらは結んだが、Jedi は見つけられない
- 候補（candidate）は比べない
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

import jedi

from graph_index_spike.application import index_repository


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--show", type=int, default=10)
    a = ap.parse_args()
    root = a.root.resolve()
    g = index_repository(root)
    nodes = {n.id: n for n in g.nodes}
    project = jedi.Project(path=root, added_sys_path=[str(root), str(root / "src")])
    edges = [e for e in g.edges if e.kind == "calls" and e.raw and e.src in nodes]
    if a.sample and len(edges) > a.sample:
        random.seed(0)
        edges = random.sample(edges, a.sample)
    lines_cache: dict[str, list[str]] = {}
    scripts: dict[str, jedi.Script] = {}
    result = Counter()
    examples: dict[str, list] = {}
    for e in edges:
        path = nodes[e.src].path
        src_lines = lines_cache.setdefault(path, (root / path).read_text().splitlines())
        if e.line - 1 >= len(src_lines):
            continue
        text = src_lines[e.line - 1]
        # 名前の途中で当たらないように（`Route` が `APIRouter` の中で当たるなど）
        m = re.search(r"(?<![\w.])" + re.escape(e.raw) + r"(?!\w)", text)
        col = m.start() if m else -1
        if col < 0:
            result["skip"] += 1
            continue
        col += len(e.raw) - 1
        script = scripts.setdefault(path, jedi.Script(path=root / path, project=project))
        try:
            defs = script.goto(e.line, col, follow_imports=True)
        except Exception:  # noqa: BLE001  Jedi は読めない式で何でも投げる。計測なので数えない
            defs = []
        internal = [
            d
            for d in defs
            if d.module_path
            and str(d.module_path).startswith(str(root))
            and d.type in ("function", "class")
        ]
        ours = nodes.get(e.dst) if e.dst else None
        if e.status == "candidate":
            # 候補は「行き着くかもしれない先」で、Jedi の 1 つの答えとは比べない
            result["candidate_not_compared"] += 1
            continue
        if e.status == "resolved" and ours is not None:
            if not internal:
                key = "jedi_unknown"
            elif any(
                Path(d.module_path).relative_to(root).as_posix() == ours.path
                and (
                    d.line in (ours.line_start, ours.line_start + 1)
                    # こちらは C(...) を C.__init__ に結ぶ。Jedi はクラス C を指す
                    or (
                        ours.name == "__init__"
                        and d.full_name
                        and e.dst.rsplit(".", 1)[0] == d.full_name.removeprefix("")
                    )
                    or (
                        ours.name == "__init__"
                        and d.type == "class"
                        and e.dst.rsplit(".", 1)[0].endswith("." + d.name)
                    )
                )
                for d in internal
            ):
                key = "match"
            else:
                key = "mismatch"
        else:
            key = "missed" if internal else "agree_not_internal"
        result[key] += 1
        examples.setdefault(key, []).append(
            f"{path}:{e.line} {e.raw} ours={e.dst or e.status} jedi="
            f"{[f'{d.full_name}' for d in internal][:2]}"
        )
    print(json.dumps(result, indent=2))
    for k in ("mismatch", "missed", "jedi_unknown"):
        for x in examples.get(k, [])[: a.show]:
            print(f"[{k}] {x}")


if __name__ == "__main__":
    main()

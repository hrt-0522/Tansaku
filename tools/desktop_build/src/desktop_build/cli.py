"""desktop-build：Tansaku Desktop の .app を作る・確かめる・入れる（ADR 0056）。

uv run --project tools/desktop_build desktop-build build     # 作る（最後に確かめる）
uv run --project tools/desktop_build desktop-build install   # /Applications に入れる
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from desktop_build.check import run_check
from desktop_build.measure import measure
from desktop_build.plan import Step, app_path, build_plan, check_plan, desktop_dir, install_plan
from desktop_build.secrets_scan import scan


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _run(step: Step) -> None:
    print(f"== {step.name}: {' '.join(step.argv)}", flush=True)
    subprocess.run(step.argv, cwd=step.cwd, check=True)


def _clean(app: Path) -> bool:
    """.app に秘密の値や入ってはいけないファイルが無いか（Issue #247）。値そのものは出さない。"""
    print(f"== scan: {app}", flush=True)
    found = scan(app)
    for f in found:
        print(f"- {f.path}：{f.kind}", file=sys.stderr)
    if found:
        print(
            "秘密の値か、入ってはいけないファイルがある。この .app は入れない・配らない",
            file=sys.stderr,
        )
    return not found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="desktop-build")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build", help="画面・Engine・.app を作り、Engine を確かめる")
    sub.add_parser("check", help="まとめた Engine が起きて答えるかだけを確かめる")
    sub.add_parser("scan", help="作った .app に秘密の値が入っていないかだけを確かめる")
    report = sub.add_parser("measure", help="完成した .app の展開容量と内訳を調べる")
    report.add_argument("--arch", choices=("arm64", "x86_64"), required=True)
    report.add_argument("app", type=Path, nargs="?")
    inst = sub.add_parser("install", help="作った .app を入れる")
    inst.add_argument("--apps", default="/Applications")
    args = parser.parse_args(argv)
    root = repo_root()
    if args.command == "measure":
        try:
            print(measure(args.app or app_path(root), args.arch))
        except (OSError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    if args.command == "build":
        icons = (desktop_dir(root) / "icons" / "icon.icns").exists()
        steps = build_plan(root, have_icons=icons)
        for step in steps[:-1]:
            _run(step)
        problems = run_check(check_plan(root)[0])
        if problems:
            print("まとめた Engine に問題：\n- " + "\n- ".join(problems), file=sys.stderr)
            return 1
        _run(steps[-1])
        if not _clean(app_path(root)):
            return 1
        print(f"できた：{app_path(root)}")
        return 0
    if args.command == "scan":
        return 0 if _clean(app_path(root)) else 1
    if args.command == "check":
        problems = run_check(check_plan(root)[0])
        for p in problems:
            print(f"- {p}", file=sys.stderr)
        return 1 if problems else 0
    if not _clean(app_path(root)):
        return 1
    for step in install_plan(root, Path(args.apps)):
        _run(step)
    return 0


if __name__ == "__main__":
    sys.exit(main())

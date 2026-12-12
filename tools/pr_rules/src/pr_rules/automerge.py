"""自動マージ：PR の head のチェックが全部通っていれば squash でマージする（開発の約束）。

使い方（GitHub Actions の workflow_run から）：automerge --sha <head の sha>
環境変数 GITHUB_TOKEN・GITHUB_REPOSITORY を使う。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass

from pr_rules.freshness import is_doc

PASSING = {"success", "skipped", "neutral"}


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    conclusion: str | None


def decide(
    checks: Iterable[Check],
    required: Iterable[str],
    *,
    draft: bool,
    ignore: Iterable[str] = (),
) -> tuple[str, str]:
    """("merge" | "wait" | "skip", 理由) を返す。checks は新しい順（GitHub の API の順）。"""
    if draft:
        return "skip", "下書きの PR"
    latest: dict[str, Check] = {}
    for check in checks:
        if check.name not in ignore:
            latest.setdefault(check.name, check)
    failed = sorted(
        n for n, ch in latest.items() if ch.status == "completed" and ch.conclusion not in PASSING
    )
    if failed:
        return "skip", "落ちたチェック：" + ", ".join(failed)
    missing = sorted(set(required) - set(latest))
    if missing:
        return "wait", "まだ無いチェック：" + ", ".join(missing)
    running = sorted(n for n, ch in latest.items() if ch.status != "completed")
    if running:
        return "wait", "走っているチェック：" + ", ".join(running)
    return "merge", ""


class GitHub:
    def __init__(self, repo: str, token: str):
        self.repo = repo
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            f"https://api.github.com/repos/{self.repo}/{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as res:
            raw = res.read()
        return json.loads(raw) if raw else None

    def checks(self, sha: str) -> list[Check]:
        out: list[Check] = []
        page = 1
        while True:
            data = self.call("GET", f"commits/{sha}/check-runs?per_page=100&page={page}")
            runs = data["check_runs"]
            out += [Check(r["name"], r["status"], r["conclusion"]) for r in runs]
            if len(runs) < 100:
                return out
            page += 1

    def files(self, number: int) -> list[str]:
        out: list[str] = []
        page = 1
        while True:
            data = self.call("GET", f"pulls/{number}/files?per_page=100&page={page}")
            out += [f["filename"] for f in data]
            if len(data) < 100:
                return out
            page += 1


RULES = ("pr-rules", "docs-freshness")
CI = ("product", "projects")


def required_checks(files: Iterable[str]) -> tuple[str, ...]:
    """文書でないファイルを変えた PR は ci.yml も走る（paths-ignore と同じ分け方）ので、それも待つ。"""
    return RULES + CI if any(not is_doc(f) for f in files) else RULES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--dispatch", default="ci.yml", help="マージのあと main で動かす workflow")
    args = parser.parse_args(argv)
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])

    pulls = [
        p
        for p in gh.call("GET", f"commits/{args.sha}/pulls")
        if p["state"] == "open" and p["head"]["sha"] == args.sha
    ]
    if not pulls:
        print("この sha を head に持つ開いた PR が無い")
        return 0
    for pr in pulls:
        required = required_checks(gh.files(pr["number"]))
        action, reason = decide(
            gh.checks(args.sha),
            required,
            draft=pr["draft"],
            ignore=("automerge",),
        )
        print(f"#{pr['number']}: {action} {reason}")
        if action != "merge":
            continue
        try:
            gh.call(
                "PUT",
                f"pulls/{pr['number']}/merge",
                {"merge_method": "squash", "sha": args.sha},
            )
        except urllib.error.HTTPError as e:
            print(f"::error::#{pr['number']} をマージできなかった：{e.code} {e.read().decode()}")
            return 1
        print(f"#{pr['number']} を squash でマージした")
        if pr["head"]["repo"] and pr["head"]["repo"]["full_name"] == gh.repo:
            try:
                gh.call("DELETE", f"git/refs/heads/{pr['head']['ref']}")
                print(f"ブランチ {pr['head']['ref']} を消した")
            except urllib.error.HTTPError as e:
                print(f"::warning::ブランチを消せなかった：{e.code}")
        # GITHUB_TOKEN のマージでは main の push の CI が動かないので、ここで動かす（文書だけなら要らない）
        if set(CI) <= set(required):
            gh.call("POST", f"actions/workflows/{args.dispatch}/dispatches", {"ref": "main"})
    return 0


if __name__ == "__main__":
    sys.exit(main())

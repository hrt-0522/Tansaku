"""GitHub Actions から PR の決まりを確かめる。

使い方：check-pr-rules --event "$GITHUB_EVENT_PATH" [--repo owner/name] [--no-issue-check]
Issue を確かめるときは環境変数 GITHUB_TOKEN を使う（標準の部品だけで GitHub の REST API を呼ぶ）。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from pr_rules.freshness import check_freshness
from pr_rules.rules import PullRequest, check


def github_issue_state(repo: str, token: str):
    def state(number: int) -> str | None:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/issues/{number}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                data = json.load(res)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        if "pull_request" in data:  # PR は Issue として数えない
            return None
        return data["state"]

    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, type=Path)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--no-issue-check", action="store_true")
    args = parser.parse_args(argv)

    event = json.loads(args.event.read_text(encoding="utf-8"))["pull_request"]
    pr = PullRequest(branch=event["head"]["ref"], title=event["title"], body=event.get("body"))
    issue_state = None
    if not args.no_issue_check:
        token = os.environ.get("GITHUB_TOKEN")
        if not token or not args.repo:
            print("GITHUB_TOKEN と --repo が要る（Issue を確かめないなら --no-issue-check）")
            return 2
        issue_state = github_issue_state(args.repo, token)

    errors = check(pr, issue_state)
    for e in errors:
        print(f"::error::{e}")
    if errors:
        print(f"PR の決まりに {len(errors)} 件外れた（docs/development/contributing.md）")
        return 1
    print("PR の決まりは全部守られている")
    return 0


def freshness_main(argv: list[str] | None = None) -> int:
    """使い方：check-docs-freshness --files <変えたファイルの一覧> --body <PR の本文>"""
    parser = argparse.ArgumentParser(description=freshness_main.__doc__)
    parser.add_argument("--files", required=True, type=Path)
    parser.add_argument("--body", required=True, type=Path)
    args = parser.parse_args(argv)
    files = args.files.read_text(encoding="utf-8").splitlines()
    errors = check_freshness(files, args.body.read_text(encoding="utf-8"))
    for e in errors:
        print(f"::error::{e}")
    if errors:
        return 1
    print("文書の鮮度は守られている")
    return 0


if __name__ == "__main__":
    sys.exit(main())

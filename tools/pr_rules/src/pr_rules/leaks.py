"""秘密の値と個人のメールアドレスが PR に入っていないかを確かめる（ADR 0029）。

公開のリポジトリにしても困らないように、次を落とす。
- PR のコミットの作者・コミッターのメールが noreply でない
- PR で足した行に、秘密の値の形か、許した形でないメールアドレスがある

見つけた値そのものは出さない（Actions のログに残るので）。出すのはファイル・行・種類だけ。
使い方：check-leaks --pr <番号>（環境変数 GITHUB_TOKEN・GITHUB_REPOSITORY）
"""

import argparse
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

NOREPLY_ADDRESSES = {"noreply@github.com", "noreply@anthropic.com"}
NOREPLY_SUFFIX = "@users.noreply.github.com"

# 文書や例に書いてよいメールアドレスの形
ALLOWED_DOMAINS = {"users.noreply.github.com", "example.com", "example.org", "example.net"}
ALLOWED_TLDS = (".example", ".test", ".invalid", ".localhost")
ALLOWED_ADDRESSES = NOREPLY_ADDRESSES | {"git@github.com"}

SECRETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "GitHub のトークン",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})"),
    ),
    ("Anthropic の API キー", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI の API キー", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}")),
    ("AWS のアクセスキー", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("秘密鍵", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("Slack のトークン", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("Google の API キー", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True)
class Commit:
    sha: str
    author_email: str
    committer_email: str


@dataclass(frozen=True)
class Leak:
    path: str
    line: int
    kind: str


def _noreply(email: str) -> bool:
    e = email.lower()
    return e in NOREPLY_ADDRESSES or e.endswith(NOREPLY_SUFFIX)


def bad_commit_emails(commits: Iterable[Commit]) -> list[str]:
    errors = []
    for c in commits:
        for role, email in (("作者", c.author_email), ("コミッター", c.committer_email)):
            if not _noreply(email):
                errors.append(
                    f"コミット {c.sha[:7]} の{role}のメールが noreply でない"
                    "（git config user.email を GitHub の noreply にする）"
                )
    return errors


def _allowed_email(address: str, domain: str) -> bool:
    a, d = address.lower(), domain.lower()
    return (
        a in ALLOWED_ADDRESSES
        or d in ALLOWED_DOMAINS
        or d.endswith(ALLOWED_TLDS)
        or a.endswith(NOREPLY_SUFFIX)
    )


def _scan(text: str) -> list[str]:
    kinds = [kind for kind, pat in SECRETS if pat.search(text)]
    for m in EMAIL.finditer(text):
        if not _allowed_email(m.group(0), m.group(1)):
            kinds.append("個人のメールアドレス")
            break
    return kinds


def find_leaks(patches: Mapping[str, str]) -> list[Leak]:
    """patches はファイルの道筋から unified diff（GitHub の files の patch）へ。足した行だけを見る。"""
    found: list[Leak] = []
    for path, text in patches.items():
        line = 0
        for raw in text.splitlines():
            if m := HUNK.match(raw):
                line = int(m.group(1))
                continue
            if raw.startswith("+"):
                found += [Leak(path, line, k) for k in _scan(raw[1:])]
                line += 1
            elif raw.startswith(" "):
                line += 1
    return found


def main(argv: list[str] | None = None) -> int:
    from pr_rules.automerge import GitHub

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", required=True, type=int)
    args = parser.parse_args(argv)
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])

    commits: list[Commit] = []
    patches: dict[str, str] = {}
    page = 1
    while True:
        data = gh.call("GET", f"pulls/{args.pr}/commits?per_page=100&page={page}")
        commits += [
            Commit(c["sha"], c["commit"]["author"]["email"], c["commit"]["committer"]["email"])
            for c in data
        ]
        if len(data) < 100:
            break
        page += 1
    page = 1
    while True:
        data = gh.call("GET", f"pulls/{args.pr}/files?per_page=100&page={page}")
        patches |= {f["filename"]: f.get("patch", "") for f in data}
        if len(data) < 100:
            break
        page += 1

    errors = bad_commit_emails(commits)
    errors += [f"{x.path}:{x.line} に{x.kind}の形がある" for x in find_leaks(patches)]
    for e in errors:
        print(f"::error::{e}")
    if errors:
        print("値はログに出していない。手元で直して push し直す（履歴に残ったら、鍵は作り直す）")
        return 1
    print(f"コミット {len(commits)} 件・ファイル {len(patches)} 件に、秘密の値と個人のメールは無い")
    return 0


if __name__ == "__main__":
    sys.exit(main())

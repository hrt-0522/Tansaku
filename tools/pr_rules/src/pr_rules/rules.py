"""PR の決まりを確かめる（docs/development/contributing.md の「ブランチ名」「PR」）。"""

import re
from collections.abc import Callable
from dataclasses import dataclass

TYPES = ("feat", "fix", "refactor", "perf", "docs", "test", "ci", "build", "chore")
_TYPES = "|".join(TYPES)
BRANCH = re.compile(rf"^(?P<type>{_TYPES})/(?P<number>[1-9][0-9]*)-[a-z0-9]+(?:-[a-z0-9]+)*$")
TITLE = re.compile(rf"^(?:{_TYPES})(?:\([a-z0-9][a-z0-9_./-]*\))?!?: \S.*$")
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?) #([0-9]+)\b", re.IGNORECASE)

# Issue の番号を受け、"open" か "closed" を返す。無ければ None
IssueState = Callable[[int], str | None]


@dataclass(frozen=True)
class PullRequest:
    branch: str
    title: str
    body: str | None


def check(pr: PullRequest, issue_state: IssueState | None) -> list[str]:
    """外れた決まりを、直し方の分かる言葉で返す。空なら通る。"""
    errors: list[str] = []
    branch = BRANCH.match(pr.branch)
    if not branch:
        errors.append(
            f"ブランチ名 `{pr.branch}` が `<type>/<Issue 番号>-<英小文字のケバブケース>` の形でない"
            f"（type は {', '.join(TYPES)}）"
        )
    if not TITLE.match(pr.title):
        errors.append(
            f"タイトル `{pr.title}` が Conventional Commits の `<type>(<scope>): <要約>` の形でない"
            f"（type は {', '.join(TYPES)}）"
        )
    closes = [int(n) for n in CLOSES.findall(pr.body or "")]
    if not closes:
        errors.append("本文に `Closes #番号` が無い")
    if branch and closes and int(branch["number"]) not in closes:
        errors.append(
            f"ブランチ名の番号 #{branch['number']} が、本文の Closes の番号"
            f"（{', '.join(f'#{n}' for n in closes)}）に無い"
        )
    if issue_state is not None:
        for number in sorted(set(closes)):
            state = issue_state(number)
            if state is None:
                errors.append(f"Issue #{number} が無い")
            elif state != "open":
                errors.append(f"Issue #{number} が閉じている")
    return errors

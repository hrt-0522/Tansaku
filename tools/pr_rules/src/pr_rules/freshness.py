"""文書の鮮度：コードを変えた PR は、文書も同じ PR で直す（docs/README.md・開発の約束）。"""

import re
from pathlib import PurePosixPath

NO_DOCS = re.compile(r"文書の変更なし[：:]\s*\S")


def is_doc(path: str) -> bool:
    return path.startswith("docs/") or path.endswith(".md")


def needs_no_doc(path: str) -> bool:
    """テストと lock は文書を直さなくてよい。"""
    p = PurePosixPath(path)
    return p.name.endswith(".lock") or "tests" in p.parts


def check_freshness(files: list[str], body: str | None) -> list[str]:
    files = [f for f in files if f]
    if any(is_doc(f) for f in files):
        return []
    code = [f for f in files if not needs_no_doc(f)]
    if not code or NO_DOCS.search(body or ""):
        return []
    return [
        "コードを変えたのに文書を直していない："
        + ", ".join(code)
        + "。対応する文書を同じ PR で直すか、本文に `文書の変更なし：<理由>` を書く"
    ]

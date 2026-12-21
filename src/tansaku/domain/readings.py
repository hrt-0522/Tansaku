"""解析に成功した直近の異なる二版（ADR 0087）。"""

from dataclasses import dataclass
from typing import Literal

Change = Literal["added", "modified", "deleted", "unchanged"]


@dataclass(frozen=True)
class Reading:
    commit: str | None
    fingerprint: str
    files: dict[str, str]  # ワークスペースから読んだ相対パス → SHA-256


@dataclass(frozen=True)
class Readings:
    repo: str
    current: Reading
    previous: Reading | None = None

    def advance(self, reading: Reading) -> "Readings":
        if self.current == reading:
            return self
        return Readings(self.repo, reading, self.current)

    def changes(self) -> dict[str, Change] | None:
        """初回は比較できない。空の入力どうしの比較は空の辞書。"""
        if self.previous is None:
            return None
        before, after = self.previous.files, self.current.files
        result: dict[str, Change] = {}
        for path in sorted(before.keys() | after.keys()):
            if path not in before:
                result[path] = "added"
            elif path not in after:
                result[path] = "deleted"
            elif before[path] != after[path]:
                result[path] = "modified"
            else:
                result[path] = "unchanged"
        return result

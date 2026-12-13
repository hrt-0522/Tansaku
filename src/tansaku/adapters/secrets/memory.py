"""メモリの置き場。テストとキーチェーンの無いところ用。プロセスが終われば消える。"""

from __future__ import annotations


class MemoryCredentialStore:
    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self._data.get(name)

    def set(self, name: str, value: str) -> None:
        self._data[name] = value

    def delete(self, name: str) -> None:
        self._data.pop(name, None)

    def values(self) -> list[str]:
        return list(self._data.values())

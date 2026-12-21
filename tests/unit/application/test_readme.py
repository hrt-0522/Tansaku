"""全体像と本の材料に入る README の境界を確かめる。"""

from collections.abc import Callable
from typing import Any

import pytest

from tansaku.application.usecases import insight, narrator, source_tool
from tansaku.application.usecases.course import course
from tansaku.application.usecases.source_tool import Reader
from tansaku.domain.map import CodeMap


def _overview(read: Reader | None) -> dict[str, Any]:
    return insight._overview_input(CodeMap(), {}, read, "whole")[1]


def _book(read: Reader | None) -> dict[str, Any]:
    m = CodeMap()
    return narrator.book_pack(m, course(m), read, {})


@pytest.mark.parametrize(("pack", "limit"), [(_overview, 120), (_book, 150)])
def test_候補順に探し最初に読めた本文を行数で切る(
    pack: Callable[[Reader | None], dict[str, Any]], limit: int
) -> None:
    tried = []
    lines = [str(i) for i in range(151)]

    def read(path: str) -> str:
        tried.append(path)
        if path == "README.md":
            raise PermissionError
        if path != "README":
            raise OSError
        return "\r\n".join(lines)

    assert pack(read)["readme"] == "\n".join(lines[:limit])
    assert tried == ["README.md", "README.rst", "README.txt", "README"]


@pytest.mark.parametrize("pack", [_overview, _book])
def test_空のファイルなら探索を止め未検出なら材料に含めない(
    pack: Callable[[Reader | None], dict[str, Any]],
) -> None:
    def empty(path: str) -> str:
        assert path == "README.md"
        return ""

    def missing(path: str) -> str:
        raise FileNotFoundError(path)

    assert pack(empty)["readme"] == ""
    assert "readme" not in pack(missing)
    assert "readme" not in pack(None)


def test_KeyErrorは全体像で伝播し本では次の候補を読む() -> None:
    read = {"README.rst": "次の候補"}.__getitem__
    with pytest.raises(KeyError, match="README.md"):
        _overview(read)
    assert _book(read)["readme"] == "次の候補"


def test_読み込み中の想定外の例外は隠さない() -> None:
    def read(path: str) -> str:
        raise ValueError(path)

    with pytest.raises(ValueError, match="README.md"):
        source_tool.read_readme(read, 120)

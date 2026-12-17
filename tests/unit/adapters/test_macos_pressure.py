import ctypes
import sys
from typing import Any
from unittest.mock import Mock

import pytest


def test_他OSではsysctlを開かない(monkeypatch: pytest.MonkeyPatch) -> None:
    from tansaku.adapters import memory_pressure as mac

    monkeypatch.setattr(sys, "platform", "linux")
    lib = Mock()
    monkeypatch.setattr(ctypes, "CDLL", lib)
    assert mac.reader() is None
    lib.assert_not_called()


@pytest.mark.parametrize(
    ("value", "rc", "expected"), [(1, 0, 1), (2, 0, 2), (4, 0, 4), (3, 0, None), (1, -1, None)]
)
def test_Darwinの現在値(
    monkeypatch: pytest.MonkeyPatch, value: int, rc: int, expected: int | None
) -> None:
    from tansaku.adapters import memory_pressure as mac

    monkeypatch.setattr(sys, "platform", "darwin")

    def get(name: bytes, out: Any, size: Any, new: Any, length: int) -> int:
        assert name == b"kern.memorystatus_vm_pressure_level"
        assert size._obj.value == ctypes.sizeof(ctypes.c_int) and new is None and length == 0
        out._obj.value = value
        return rc

    lib = Mock()
    lib.return_value.sysctlbyname.side_effect = get
    monkeypatch.setattr(ctypes, "CDLL", lib)
    read = mac.reader()
    assert read is not None and read() == expected

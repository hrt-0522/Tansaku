"""macOS が現在報告しているメモリプレッシャーを読む（ADR 0075）。"""

import ctypes
import sys
from collections.abc import Callable


def reader() -> Callable[[], int | None] | None:
    if sys.platform != "darwin":
        return None
    return _read


def _read() -> int | None:
    try:
        sysctl = ctypes.CDLL(None).sysctlbyname
        sysctl.argtypes = [
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        sysctl.restype = ctypes.c_int
        level = ctypes.c_int()
        size = ctypes.c_size_t(ctypes.sizeof(level))
        rc = sysctl(
            b"kern.memorystatus_vm_pressure_level", ctypes.byref(level), ctypes.byref(size), None, 0
        )
    except (AttributeError, OSError, ctypes.ArgumentError):
        return None
    if rc or size.value != ctypes.sizeof(level) or level.value not in (1, 2, 4):
        return None
    return level.value

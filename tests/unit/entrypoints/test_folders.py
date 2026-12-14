# Mac の Finder の選択の窓（Issue #125）。osascript は動かさず、呼び方と答えの読み方だけを確かめる。
import subprocess

import pytest

from tansaku.entrypoints.server import folders


def run_returning(code: int, out: str = "", err: str = ""):  # type: ignore[no-untyped-def]
    calls: list[list[str]] = []

    def run(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, code, out, err)

    return run, calls


def test_選んだ場所を返し_終わりの斜線を取る() -> None:
    run, calls = run_returning(0, "/Users/u/src/app/\n")
    assert folders.mac_choose_folder("/Users/u/src", run=run, system="Darwin") == "/Users/u/src/app"
    script = " ".join(calls[0])
    assert calls[0][0] == "osascript"
    assert "choose folder" in script
    assert "/Users/u/src" in script


def test_やめたら_None() -> None:
    run, _ = run_returning(1, "", "execution error: User canceled. (-128)")
    assert folders.mac_choose_folder(None, run=run, system="Darwin") is None


def test_Mac_でなければ出せない() -> None:
    run, calls = run_returning(0, "/x/")
    with pytest.raises(folders.PickerUnavailable):
        folders.mac_choose_folder(None, run=run, system="Linux")
    assert calls == []


def test_osascript_が失敗したら出せない() -> None:
    run, _ = run_returning(1, "", "execution error: No user interaction allowed. (-1713)")
    with pytest.raises(folders.PickerUnavailable):
        folders.mac_choose_folder(None, run=run, system="Darwin")


def test_始める場所の引用符は逃がす() -> None:
    run, calls = run_returning(0, "/a/")
    folders.mac_choose_folder('/tmp/a"b', run=run, system="Darwin")
    assert '\\"' in " ".join(calls[0])

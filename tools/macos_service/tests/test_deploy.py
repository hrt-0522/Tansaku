from pathlib import Path

import pytest

from tansaku_service.agents import SERVER_LABEL, Layout
from tansaku_service.deploy import Failed, needs_deploy, update


class FakeRunner:
    def __init__(self, remote: str = "bbb", fail_on: str | None = None) -> None:
        self.calls: list[list[str]] = []
        self.remote = remote
        self.fail_on = fail_on

    def __call__(self, args: list[str], cwd: Path | None = None) -> str:
        self.calls.append(args)
        if self.fail_on and self.fail_on in args:
            raise Failed(f"{' '.join(args)} が落ちた")
        if args[-1] == "origin/main" and "rev-parse" in args:
            return self.remote + "\n"
        return ""


def lay(tmp_path: Path) -> Layout:
    return Layout.default(tmp_path, uv="uv", path="/usr/bin", uid=501)


def test_needs_deploy() -> None:
    assert needs_deploy(None, "a")
    assert needs_deploy("a", "b")
    assert not needs_deploy("a", "a")


def test_update_does_nothing_when_main_has_not_moved(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    layout.state_file.parent.mkdir(parents=True)
    layout.state_file.write_text("bbb\n")
    run = FakeRunner(remote="bbb")
    assert update(layout, run) is False
    assert not any("reset" in c for c in run.calls)
    assert not any("kickstart" in c for c in run.calls)


def test_update_pulls_builds_then_restarts_and_remembers(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    run = FakeRunner(remote="ccc")
    assert update(layout, run) is True
    flat = [" ".join(c) for c in run.calls]
    order = [
        next(i for i, c in enumerate(flat) if "fetch" in c),
        next(i for i, c in enumerate(flat) if "reset" in c and c.endswith("--hard ccc")),
        next(i for i, c in enumerate(flat) if "sync --locked" in c),
        next(i for i, c in enumerate(flat) if "npm ci" in c),
        next(i for i, c in enumerate(flat) if "npm run build" in c),
        next(i for i, c in enumerate(flat) if "kickstart" in c),
    ]
    assert order == sorted(order)
    assert flat[order[-1]].endswith(f"gui/501/{SERVER_LABEL}")
    assert layout.state_file.read_text().strip() == "ccc"


def test_failed_build_keeps_running_server_and_retries_next_time(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    run = FakeRunner(remote="ccc", fail_on="build")
    with pytest.raises(Failed):
        update(layout, run)
    assert not any("kickstart" in c for c in run.calls)
    assert not layout.state_file.exists()


def test_update_waits_while_server_is_busy(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    run = FakeRunner(remote="ccc")
    assert update(layout, run, busy=lambda: True, now=lambda: 1000.0) is False
    assert run.calls == []  # 取り込みもしない（動いているクローンを書き換えない）
    assert layout.busy_file.read_text().strip() == "1000.0"
    # まだ 60 分たっていなければ、次の回も待つ
    assert update(layout, run, busy=lambda: True, now=lambda: 1000.0 + 59 * 60) is False
    assert run.calls == []


def test_update_goes_ahead_after_waiting_too_long(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    layout.busy_file.parent.mkdir(parents=True, exist_ok=True)
    layout.busy_file.write_text("1000.0\n")
    run = FakeRunner(remote="ccc")
    assert update(layout, run, busy=lambda: True, now=lambda: 1000.0 + 61 * 60) is True
    assert any("kickstart" in c for c in run.calls)
    assert not layout.busy_file.exists()


def test_update_forgets_waiting_once_server_is_free(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    layout.busy_file.parent.mkdir(parents=True, exist_ok=True)
    layout.busy_file.write_text("1000.0\n")
    run = FakeRunner(remote="ccc")
    assert update(layout, run, busy=lambda: False, now=lambda: 1100.0) is True
    assert not layout.busy_file.exists()

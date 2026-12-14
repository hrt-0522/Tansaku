import plistlib
from pathlib import Path
from typing import Self

from tansaku_service.agents import SERVER_LABEL, UPDATE_LABEL, Layout
from tansaku_service.cli import install, uninstall
from tansaku_service.deploy import Failed


class FakeRunner:
    def __init__(self, loaded: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.loaded = loaded

    def __call__(self, args: list[str], cwd: Path | None = None) -> str:
        self.calls.append(args)
        if args[:2] == ["launchctl", "bootout"] and not self.loaded:
            raise Failed("読み込まれていない")
        if "rev-parse" in args:
            return "abc\n"
        return ""


def lay(tmp_path: Path) -> Layout:
    return Layout.default(tmp_path, uv="uv", path="/usr/bin", uid=501)


def test_install_clones_builds_writes_agents_and_loads_them(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    run = FakeRunner()
    install(layout, "https://github.com/o/r.git", run, wait=lambda _: True)
    flat = [" ".join(c) for c in run.calls]
    assert any(c.startswith("git clone") and c.endswith(str(layout.app_dir)) for c in flat)
    assert any("npm run build" in c for c in flat)
    for label in (SERVER_LABEL, UPDATE_LABEL):
        path = layout.plist_path(label)
        assert plistlib.loads(path.read_bytes())["Label"] == label
        assert f"launchctl bootstrap gui/501 {path}" in flat
    assert layout.log_dir.is_dir()
    assert layout.state_file.read_text().strip() == "abc"


def test_install_again_reuses_clone_and_reloads(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    (layout.app_dir / ".git").mkdir(parents=True)
    run = FakeRunner(loaded=True)
    install(layout, "https://github.com/o/r.git", run, wait=lambda _: True)
    flat = [" ".join(c) for c in run.calls]
    assert not any(c.startswith("git clone") for c in flat)
    boot = [i for i, c in enumerate(flat) if "bootout" in c]
    strap = [i for i, c in enumerate(flat) if "bootstrap" in c]
    assert boot and strap and max(boot) < min(strap)


def test_uninstall_unloads_and_removes_agents_but_keeps_clone(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    layout.agents_dir.mkdir(parents=True)
    (layout.app_dir / ".git").mkdir(parents=True)
    for label in (SERVER_LABEL, UPDATE_LABEL):
        layout.plist_path(label).write_bytes(b"")
    run = FakeRunner(loaded=True)
    uninstall(layout, run)
    assert not layout.plist_path(SERVER_LABEL).exists()
    assert not layout.plist_path(UPDATE_LABEL).exists()
    assert layout.app_dir.is_dir()
    assert sum("bootout" in " ".join(c) for c in run.calls) == 2


class FlakyBootstrap(FakeRunner):
    """bootout のすぐあとの bootstrap が、何回か I/O error で落ちる。"""

    def __init__(self, fails: int) -> None:
        super().__init__(loaded=True)
        self.fails = fails

    def __call__(self, args: list[str], cwd: Path | None = None) -> str:
        if args[:2] == ["launchctl", "bootstrap"] and self.fails > 0:
            self.calls.append(args)
            self.fails -= 1
            raise Failed("Bootstrap failed: 5: Input/output error")
        return super().__call__(args, cwd)


def test_install_retries_bootstrap_until_launchd_lets_go(tmp_path: Path) -> None:
    layout = lay(tmp_path)
    (layout.app_dir / ".git").mkdir(parents=True)
    run = FlakyBootstrap(fails=2)
    slept: list[float] = []
    assert install(layout, "x", run, wait=lambda _: True, sleep=slept.append)
    flat = [" ".join(c) for c in run.calls]
    for label in (SERVER_LABEL, UPDATE_LABEL):
        assert f"launchctl bootstrap gui/501 {layout.plist_path(label)}" in flat
    assert len(slept) == 2


def test_install_gives_up_after_a_few_bootstrap_failures(tmp_path: Path) -> None:
    import pytest

    layout = lay(tmp_path)
    (layout.app_dir / ".git").mkdir(parents=True)
    run = FlakyBootstrap(fails=100)
    with pytest.raises(Failed):
        install(layout, "x", run, wait=lambda _: True, sleep=lambda _: None)


class _Resp:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "Self":
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def test_server_busy_reads_health() -> None:
    from tansaku_service.cli import server_busy

    assert server_busy(8780, lambda url, timeout: _Resp(b'{"status":"ok","busy":true}')) is True
    assert server_busy(8780, lambda url, timeout: _Resp(b'{"status":"ok","busy":false}')) is False
    # 前の版のサーバー（busy が無い）は、走っていないとみなす
    assert server_busy(8780, lambda url, timeout: _Resp(b'{"status":"ok"}')) is False


def test_server_busy_is_false_when_server_does_not_answer() -> None:
    from tansaku_service.cli import server_busy

    def down(url: str, timeout: float) -> _Resp:
        raise OSError("refused")

    assert server_busy(8780, down) is False
    assert server_busy(8780, lambda url, timeout: _Resp(b"not json")) is False

import plistlib
from pathlib import Path

from tansaku_service.agents import (
    SERVER_LABEL,
    UPDATE_LABEL,
    Layout,
    path_env,
    server_plist,
    update_plist,
)


def layout() -> Layout:
    home = Path("/Users/me")
    return Layout.default(home, uv="/Users/me/.local/bin/uv", path="/usr/bin:/bin", uid=501)


def test_server_starts_at_login_and_restarts_when_it_dies() -> None:
    p = server_plist(layout())
    assert p["Label"] == SERVER_LABEL
    assert p["RunAtLoad"] is True
    assert p["KeepAlive"] is True
    assert p["ThrottleInterval"] >= 5


def test_server_runs_tansaku_serve_from_the_service_clone_on_its_own_port() -> None:
    lay = layout()
    p = server_plist(lay)
    args = p["ProgramArguments"]
    assert args[0] == "/Users/me/.local/bin/uv"
    assert args[args.index("--project") + 1] == str(lay.app_dir)
    assert args[-4:] == ["tansaku", "serve", "--port", "8780"]
    assert p["WorkingDirectory"] == str(lay.app_dir)
    assert lay.port != 8765  # 開発で使う番号とぶつけない


def test_logs_go_to_files_under_library_logs() -> None:
    lay = layout()
    p = server_plist(lay)
    assert p["StandardOutPath"] == str(lay.log_dir / "server.log")
    assert p["StandardErrorPath"] == p["StandardOutPath"]
    assert lay.log_dir == Path("/Users/me/Library/Logs/Tansaku")


def test_plists_carry_no_secrets_only_path() -> None:
    for p in (server_plist(layout()), update_plist(layout())):
        assert set(p["EnvironmentVariables"]) <= {"PATH", "TANSAKU_DATA_DIR"}
        text = plistlib.dumps(p).decode().lower()
        for word in ("token", "api_key", "secret", "password"):
            assert word not in text


def test_update_agent_checks_main_every_few_minutes() -> None:
    lay = layout()
    p = update_plist(lay)
    assert p["Label"] == UPDATE_LABEL
    assert p["StartInterval"] == 300
    assert p["RunAtLoad"] is True
    assert "KeepAlive" not in p
    args = p["ProgramArguments"]
    assert args[args.index("--project") + 1] == str(lay.app_dir / "tools" / "macos_service")
    assert args[-2:] == ["tansaku-service", "update"]
    assert p["StandardOutPath"] == str(lay.log_dir / "update.log")


def test_plists_serialize() -> None:
    for p in (server_plist(layout()), update_plist(layout())):
        assert plistlib.loads(plistlib.dumps(p)) == p


def test_path_env_keeps_tool_dirs_first_and_drops_duplicates() -> None:
    got = path_env(["/opt/homebrew/bin/npm", "/opt/homebrew/bin/node", "/Users/me/.local/bin/uv"])
    assert got == "/opt/homebrew/bin:/Users/me/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def test_server_uses_the_data_dir_of_the_dev_clone() -> None:
    lay = Layout.default(
        Path("/Users/me"),
        uv="/u/uv",
        path="/usr/bin",
        uid=501,
        data_dir=Path("/Users/me/dev/tansaku/data"),
    )
    env = server_plist(lay)["EnvironmentVariables"]
    assert env["TANSAKU_DATA_DIR"] == "/Users/me/dev/tansaku/data"


def test_without_data_dir_the_server_env_is_only_path() -> None:
    assert set(server_plist(layout())["EnvironmentVariables"]) == {"PATH"}

import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.usecases import credentials
from tansaku.entrypoints.server.app import create_app


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_git_diff(tmp_path: Path, provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "repo"
    src.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
            cwd=src,
            check=True,
        )

    git("init", "-q")
    model = AsyncMock()
    secrets = MemoryCredentialStore()
    c = TestClient(
        create_app(cache_dir=tmp_path / "data", credentials=secrets, architect_model=model)
    )

    def publish() -> str:
        return str(c.post("/api/maps", json={"source": str(src)}).json()["id"])

    rust = src / "worker.rs"
    prefix = "// filler\n" * 3000 + "pub fn run() {\n"
    rust.write_text(prefix + "    save(1);\n}\n")
    (src / "gone.rs").write_text("pub fn old() {}")
    f = src / "a.py"
    f.write_text("def run():\n    return 1")
    (src / "gone.py").write_text("x=1")
    git("add", ".")
    git("commit", "-qm", "one")
    url = f"/api/maps/{publish()}/reading-changes"
    f.write_text("def run():\n    return 2")
    rust.write_text(prefix + "    save(2);\n}\n")
    (src / "gone.rs").unlink()
    (src / "main.rs").write_text("mod worker; fn main() { worker::run(); }")
    (src / "gone.py").unlink()
    (src / "new.py").write_text("x=3")
    (src / "main.go").write_text("package main\nfunc main() {}\n")
    git("add", ".")
    git("commit", "-qm", "two")
    publish()
    if provider == "codex":
        monkeypatch.setattr("tansaku.adapters.llm.codex.status", lambda _: {"configured": False})
        monkeypatch.setattr("tansaku.adapters.llm.codex.CodexModel", lambda _: model)
        assert c.put("/api/settings/provider", json={"provider": provider}).is_success
    pair = c.get(url).json()
    body = {
        "file": "a.py",
        "provider": provider,
        "previous": pair["previous"],
        "current": pair["current"],
    }
    preview = url + "/preview"
    diff = c.post(preview, json=body).json()
    assert diff["verified"] and "return 1" in str(diff["before"])
    response = c.post(preview, json={**body, "file": "worker.rs"})
    assert response.status_code == 200
    rust_diff = response.json()
    assert rust_diff["verified"]
    for side, value in (("before", 1), ("after", 2)):
        assert [row for row in rust_diff[side] if row["changed"]] == [
            {"line": 3002, "quote": f"    save({value});", "changed": True}
        ]
    for name in ["gone.py", "new.py", "main.go", "gone.rs", "main.rs"]:
        assert c.post(preview, json={**body, "file": name}).json()["verified"]
    assert c.post(preview, json={**body, "file": "../a.py"}).status_code == 422
    send = {**body, "preview": diff["token"], "allow_previous": True}
    assert c.post(url, json=send).status_code == 409
    assert c.put(
        url.replace("reading-changes", "insights/consent"),
        json={"provider": provider, "allow": True},
    ).is_success
    if provider == "claude":
        credentials.save(secrets, "api_key", "x" * 30)
    else:
        monkeypatch.setattr("tansaku.adapters.llm.codex.status", lambda _: {"configured": True})
    overrides: list[dict[str, object]] = [
        {"allow_previous": False},
        {"preview": "wrong"},
        {"previous": pair["current"]},
    ]
    for override in overrides:
        assert c.post(url, json={**send, **override}).status_code == 409
    model.run.assert_not_called()
    model.run.return_value = {
        "change": "1 から 2",
        "impact": "",
        "before": {"line": 2, "quote": "return 1"},
        "after": {"line": 2, "quote": "return 2"},
    }
    assert c.post(url, json=send).json()["before"]["line"] == 2
    assert not model.run.call_args.kwargs["tools"]
    assert "return 1" in model.run.call_args.kwargs["prompt"]
    model.run.return_value["before"]["quote"] = "return 2"
    assert c.post(url, json=send).status_code == 422
    f.write_text("def run():\n    return 9")
    if provider == "claude":
        credentials.clear(secrets)
    else:
        monkeypatch.setattr("tansaku.adapters.llm.codex.status", lambda _: {"configured": False})
    publish()
    assert c.post(url, json=send).status_code == 409
    now = c.get(url).json()
    fallback = c.post(
        preview, json={**body, "previous": now["previous"], "current": now["current"]}
    ).json()
    assert fallback["verified"] is False and "return" not in str(fallback)
    assert model.run.call_count == 2

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import LlmFailed
from tansaku.application.usecases import credentials
from tansaku.entrypoints.server.app import create_app


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_reading_changes(tmp_path: Path, provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    src.mkdir()
    file = src / "a.py"
    file.write_text("def f(): return 'OLD'")
    model = AsyncMock()
    model.run.return_value = {"line": 2, "quote": "return 3", "behavior": "3 を返す", "impact": ""}
    secrets = MemoryCredentialStore()
    client = TestClient(
        create_app(cache_dir=tmp_path / "data", credentials=secrets, architect_model=model)
    )

    def publish() -> str:
        return str(client.post("/api/maps", json={"source": str(src)}).json()["id"])

    url = f"/api/maps/{publish()}/reading-changes"
    assert client.get(url).json()["previous"] is None
    file.write_text("def f():\n    return 3")
    publish()
    pair = client.get(url).json()
    body: dict[str, Any] = {
        "provider": provider,
        "file": "a.py",
        "previous": pair["previous"],
        "current": pair["current"],
    }
    assert client.post(url, json=body).status_code == 409
    if provider == "codex":
        monkeypatch.setattr("tansaku.adapters.llm.codex.status", lambda _: {"configured": False})
        monkeypatch.setattr("tansaku.adapters.llm.codex.CodexModel", lambda _: model)
        assert client.put("/api/settings/provider", json={"provider": provider}).is_success
    consent = url.replace("reading-changes", "insights/consent")
    for allow in (False, True):
        assert client.put(consent, json={"provider": provider, "allow": allow}).is_success
        assert client.post(url, json=body).status_code == 409
    if provider == "claude":
        credentials.save(secrets, "api_key", "x" * 30)
    else:
        monkeypatch.setattr("tansaku.adapters.llm.codex.status", lambda _: {"configured": True})
    model.run.assert_not_called()
    result = client.post(url, json=body).json()
    assert result["function"] == "f" and result["source_sent"]
    args = model.run.call_args.kwargs
    assert not args["tools"] and "OLD" not in args["prompt"]
    assert bool(args["env"]) == (provider == "claude")
    model.run.side_effect = LlmFailed("SECRET")
    failed = client.post(url, json=body)
    assert failed.status_code == 502 and "SECRET" not in failed.text
    assert client.post(url, json={**body, "current": pair["previous"]}).status_code == 409
    assert model.run.call_count == 2

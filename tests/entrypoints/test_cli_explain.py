"""CLI の評価（ADR 0044）：同じ地図で何回か解説を作り、ブレと地図との食い違いを数える。"""

import asyncio
import json
from pathlib import Path
from typing import Any

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import ToolSpec
from tansaku.application.usecases import credentials as cred
from tansaku.application.usecases.insight import TASK_MARK
from tansaku.entrypoints.cli.main import explain_eval
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[1] / "fixtures" / "sample_repo"
KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"


class FakeArchitect:
    async def run(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[ToolSpec],
        env: dict[str, str],
        schema: dict[str, Any],
        max_turns: int,
    ) -> dict[str, Any]:
        task = json.loads(prompt.split(TASK_MARK, 1)[1])
        if task["kind"] == "modules":
            return {
                "modules": [
                    {
                        "module": m["id"],
                        "role": "役目です",
                        "detail": "説明です。",
                        "layer": None,
                        "key_defs": [d["id"] for d in m["defs"][:1]],
                    }
                    for m in task["modules"]
                ]
            }
        return {
            "overview": {"purpose": "目的です。", "how_to_read": "読み方です。", "start_at": []},
            "features": [],
        }


def test_何回か作ってブレを数える() -> None:
    m = index(SAMPLE)
    creds = MemoryCredentialStore()
    cred.save(creds, "api_key", KEY)
    model = FakeArchitect()
    got = asyncio.run(
        explain_eval(m, lambda rel: (SAMPLE / rel).read_text(), model, creds, runs=2, allow=True)
    )
    assert len(got["runs"]) == 2
    assert got["runs"][0]["modules"] == got["runs"][1]["modules"] > 0
    assert got["runs"][0]["unverified"] == 0
    assert got["stability"]["key_defs_jaccard"] == 1.0
    assert got["stability"]["only_one"] == 0

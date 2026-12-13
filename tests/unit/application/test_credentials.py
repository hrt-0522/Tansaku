"""LLM の認証（ADR 0034）。Tansaku 用に発行したものを入れ、末尾 4 文字だけ出す。"""

import pytest

from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.usecases import credentials as cred

# 本物に見えない値を、つなげて作る（秘密の値の検査に引っかけない。ADR 0029）
TOKEN = "sk-ant-" + "oat01-" + "t" * 40 + "WXYZ"
KEY = "sk-ant-" + "api03-" + "k" * 40 + "ABCD"


@pytest.fixture
def store() -> MemoryCredentialStore:
    return MemoryCredentialStore()


def test_入れていなければ_使えない(store: MemoryCredentialStore) -> None:
    assert cred.status(store) == {"configured": False, "kind": None, "last4": None}
    with pytest.raises(cred.NoCredential):
        cred.sdk_env(store)


def test_セットアップトークンは_CLAUDE_CODE_OAUTH_TOKEN_で渡し_API_キーは空にする(
    store: MemoryCredentialStore,
) -> None:
    got = cred.save(store, "setup_token", TOKEN)
    assert got == {"configured": True, "kind": "setup_token", "last4": "WXYZ"}
    assert cred.sdk_env(store) == {"CLAUDE_CODE_OAUTH_TOKEN": TOKEN, "ANTHROPIC_API_KEY": ""}


def test_API_キーは_ANTHROPIC_API_KEY_で渡し_トークンは空にする(
    store: MemoryCredentialStore,
) -> None:
    cred.save(store, "api_key", "  " + KEY + "\n")  # 前後の空白は落とす
    assert cred.status(store)["last4"] == "ABCD"
    assert cred.sdk_env(store) == {"ANTHROPIC_API_KEY": KEY, "CLAUDE_CODE_OAUTH_TOKEN": ""}


def test_入れ直すと置き換わる(store: MemoryCredentialStore) -> None:
    cred.save(store, "setup_token", TOKEN)
    cred.save(store, "api_key", KEY)
    assert cred.status(store)["kind"] == "api_key"
    assert TOKEN not in store.values()


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("setup_token", KEY),  # 取り違え
        ("api_key", TOKEN),
        ("api_key", ""),
        ("api_key", "short"),
        ("api_key", KEY[:10] + " " + KEY[10:]),
        ("password", KEY),
    ],
)
def test_おかしな値は入れず_値を文に出さない(
    store: MemoryCredentialStore, kind: str, value: str
) -> None:
    with pytest.raises(cred.InvalidCredential) as e:
        cred.save(store, kind, value)
    if len(value) > 8:
        assert value.strip() not in str(e.value)
    assert cred.status(store)["configured"] is False


def test_消すと_使えなくなる(store: MemoryCredentialStore) -> None:
    cred.save(store, "api_key", KEY)
    assert cred.clear(store) == {"configured": False, "kind": None, "last4": None}
    assert store.values() == []


# --- Git の鍵（ADR 0041）---

from tansaku.application.usecases import credentials as gc


def test_Git_の鍵はホストごと() -> None:
    from tansaku.adapters.secrets.memory import MemoryCredentialStore

    s = MemoryCredentialStore()
    gc.git_save(s, "github.com", "ghp_" + "a" * 36)
    gc.git_save(s, "git.example.com", "glpat-" + "b" * 20)
    assert gc.git_status(s) == {
        "items": [
            {"host": "git.example.com", "last4": "bbbb"},
            {"host": "github.com", "last4": "aaaa"},
        ]
    }
    assert gc.git_token(s, "github.com") == "ghp_" + "a" * 36
    assert gc.git_token(s, "gitlab.com") is None
    gc.git_clear(s, "github.com")
    assert gc.git_token(s, "github.com") is None
    assert [i["host"] for i in gc.git_status(s)["items"]] == ["git.example.com"]


def test_Git_の鍵の置き場が使えなければ_None() -> None:
    class Broken:
        def get(self, name: str) -> str | None:
            raise gc.CredentialStoreUnavailable("無い")

        def set(self, name: str, value: str) -> None: ...

        def delete(self, name: str) -> None: ...

    assert gc.git_token(Broken(), "github.com") is None

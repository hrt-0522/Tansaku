"""認証の置き場の口の約束。キーチェーンもメモリの偽物も同じ答えを返す（ADR 0034）。"""

from collections.abc import Iterator

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from tansaku.adapters.secrets.keyring_store import KeyringCredentialStore
from tansaku.adapters.secrets.memory import MemoryCredentialStore
from tansaku.application.ports import CredentialStore
from tansaku.application.usecases.credentials import CredentialStoreUnavailable

pytestmark = pytest.mark.contract


class _FakeKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.data:
            raise PasswordDeleteError(username)
        del self.data[(service, username)]


@pytest.fixture(params=["memory", "keyring"])
def store(request: pytest.FixtureRequest) -> Iterator[CredentialStore]:
    if request.param == "memory":
        yield MemoryCredentialStore()
        return
    before = keyring.get_keyring()
    keyring.set_keyring(_FakeKeyring())
    try:
        yield KeyringCredentialStore(service="tansaku-test")
    finally:
        keyring.set_keyring(before)


def test_入れて_読んで_消す(store: CredentialStore) -> None:
    assert store.get("llm.secret") is None
    store.set("llm.secret", "v1")
    store.set("llm.secret", "v2")
    assert store.get("llm.secret") == "v2"
    store.delete("llm.secret")
    assert store.get("llm.secret") is None
    store.delete("llm.secret")  # 無いものを消しても落ちない


def test_キーチェーンが無ければ_使えないと分かる() -> None:
    from keyring.backends.fail import Keyring as Fail

    before = keyring.get_keyring()
    keyring.set_keyring(Fail())  # type: ignore[no-untyped-call]
    try:
        with pytest.raises(CredentialStoreUnavailable):
            KeyringCredentialStore().get("llm.secret")
    finally:
        keyring.set_keyring(before)

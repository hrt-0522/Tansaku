"""OS のキーチェーン（keyring）の置き場（ADR 0034）。平文のファイルには置かない。"""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from tansaku.application.usecases.credentials import CredentialStoreUnavailable

SERVICE = "tansaku"


class KeyringCredentialStore:
    def __init__(self, service: str = SERVICE) -> None:
        self.service = service

    def get(self, name: str) -> str | None:
        try:
            return keyring.get_password(self.service, name)
        except KeyringError as e:
            raise CredentialStoreUnavailable(_why(e)) from None

    def set(self, name: str, value: str) -> None:
        try:
            keyring.set_password(self.service, name, value)
        except KeyringError as e:
            raise CredentialStoreUnavailable(_why(e)) from None

    def delete(self, name: str) -> None:
        try:
            keyring.delete_password(self.service, name)
        except PasswordDeleteError:
            return  # 無いものを消しても落ちない
        except KeyringError as e:
            raise CredentialStoreUnavailable(_why(e)) from None


def _why(e: Exception) -> str:
    # 例外の文に値は入らないが、念のため種類の名前だけ出す
    return f"OS のキーチェーンが使えません（{type(e).__name__}）"

"""Symmetric sealing for saved Epic device-auth secrets."""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class SecretDecryptionError(RuntimeError):
    """The stored secret cannot be opened with the configured ENCRYPTION_KEY."""


class SecretStore:
    """Fernet-backed encryption with a no-op fallback when no key is configured."""

    PREFIX = "enc:"

    def __init__(self, key: str | None) -> None:
        self._fernet: Fernet | None = None
        if key:
            try:
                self._fernet = Fernet(key.encode("ascii"))
            except Exception as exc:  # invalid key → behave like plaintext mode
                raise ValueError("ENCRYPTION_KEY is not a valid Fernet key") from exc

    @property
    def enabled(self) -> bool:
        return self._fernet is not None

    def seal(self, plaintext: str) -> str:
        if not self._fernet or plaintext.startswith(self.PREFIX):
            return plaintext
        token = self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        return self.PREFIX + token

    def open(self, value: str) -> str:
        if not value.startswith(self.PREFIX):
            return value
        if not self._fernet:
            raise SecretDecryptionError(
                "A sealed secret was found but ENCRYPTION_KEY is missing or invalid."
            )
        try:
            return self._fernet.decrypt(value[len(self.PREFIX):].encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise SecretDecryptionError(
                "Could not decrypt a saved device secret. ENCRYPTION_KEY may have changed."
            ) from exc

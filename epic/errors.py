"""Exception type for failed Epic Games API calls."""

from __future__ import annotations

from typing import Any

from ..errors import lookup_epic_error


class EpicGamesAPIError(Exception):
    """Raised when Epic returns a non-success response or cannot be reached."""

    def __init__(
        self,
        *,
        method: str = "GET",
        url: str = "",
        code: str | None = None,
        message: str | None = None,
        status: int | None = None,
        message_vars: list[str] | None = None,
        payload: Any = None,
    ) -> None:
        self.method = method.upper()
        self.url = url
        self.code = code
        self.status = status
        self.message_vars = message_vars or []
        self.payload = payload
        self.message = message or code or "Unknown EpicGamesAPIError"
        super().__init__(self.message)

    @classmethod
    def from_response(cls, method: str, url: str, status: int, payload: Any) -> "EpicGamesAPIError":
        data = payload if isinstance(payload, dict) else {}
        code = data.get("errorCode")
        message = data.get("errorMessage") or data.get("message")
        message_vars = data.get("messageVars")
        return cls(
            method=method,
            url=url,
            code=code,
            message=message,
            status=status,
            message_vars=list(message_vars) if isinstance(message_vars, list) else [],
            payload=payload,
        )

    @property
    def friendly(self) -> tuple[str, str]:
        """Human title + explanation for this failure."""
        mapped = lookup_epic_error(self.code)
        if mapped:
            return mapped
        short = (self.code or "").rsplit(".", 1)[-1].replace("_", " ").title()
        return (short or "Epic Games request failed", self.message[:400])

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        parts = [self.message]
        if self.code:
            parts.append(f"[{self.code}]")
        if self.status:
            parts.append(f"(HTTP {self.status})")
        return " ".join(parts)

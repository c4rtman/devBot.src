"""Row models for the SQLite store."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(slots=True)
class StoredAuth:
    """One linked Epic account: the device-auth triplet plus display name."""

    account_id: str
    device_id: str
    secret: str
    display_name: str
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "device_id": self.device_id,
            "secret": self.secret,
            "display_name": self.display_name,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StoredAuth":
        return cls(
            account_id=str(data["account_id"]),
            device_id=str(data["device_id"]),
            secret=str(data["secret"]),
            display_name=str(data.get("display_name") or "Unknown"),
            created_at=str(data.get("created_at") or _now_iso()),
        )

    def public_dict(self) -> dict[str, str]:
        """Safe-to-display view (no device secret)."""
        return {
            "account_id": self.account_id,
            "display_name": self.display_name,
            "created_at": self.created_at,
        }

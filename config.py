"""Environment loading and validation for devBot."""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .constants import ROOT_DIR

log = logging.getLogger(__name__)

load_dotenv(ROOT_DIR / ".env")


class ConfigError(RuntimeError):
    """Raised when required environment variables are missing or malformed."""


def _text(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int) -> int:
    raw = _text(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def _bool(name: str, default: bool) -> bool:
    raw = _text(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on", "enabled"}


@dataclass(frozen=True, slots=True)
class Settings:
    """Typed, immutable view of the process environment."""

    discord_token: str
    dev_id: int = 0
    guild_id: int | None = None
    epic_client_id: str = ""
    epic_client_secret: str = ""
    encryption_key: str | None = None
    github_token: str | None = None
    support_server_invite: str | None = None
    login_webhook_url: str | None = None
    auto_research_webhook_url: str | None = None
    database_path: Path = ROOT_DIR / "data" / "devbot.db"
    sync_commands: str = "always"
    auto_research_minutes: int = 30
    max_accounts: int = 5
    support_autosetup: bool = True
    log_level: str = "INFO"
    default_theme_color: str = "EAD7A7"
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def epic_basic_token(self) -> str:
        """Base64 ``client_id:client_secret`` accepted by the OAuth token endpoint."""
        secret = self.epic_client_secret.strip()
        if secret.lower().startswith("basic "):
            return secret.split(None, 1)[1].strip()
        pair = f"{self.epic_client_id}:{secret}".encode("utf-8")
        return base64.b64encode(pair).decode("ascii")

    @property
    def sync_mode(self) -> str:
        mode = self.sync_commands.strip().lower()
        if mode in {"always", "guild", "true", "1"}:
            return "guild" if self.guild_id else "global"
        if mode == "global":
            return "global"
        return "off"


def load_settings() -> Settings:
    """Read ``.env`` + process environment into a validated :class:`Settings`."""
    problems: list[str] = []
    notes: list[str] = []

    token = _text("DISCORD_TOKEN")
    if not token:
        problems.append("DISCORD_TOKEN is required")

    epic_client_id = _text("EPIC_CLIENT_ID")
    if not epic_client_id:
        problems.append("EPIC_CLIENT_ID is required")

    dev_id = _int("DEV_ID", 0)
    if not dev_id:
        notes.append("DEV_ID is not set — developer-only commands will reject everyone")

    guild_raw = _text("GUILD_ID")
    guild_id = _int("GUILD_ID", 0) or None if guild_raw else None

    encryption_key = _text("ENCRYPTION_KEY") or None
    if encryption_key:
        try:
            from cryptography.fernet import Fernet

            Fernet(encryption_key.encode("ascii"))
        except Exception:
            notes.append("ENCRYPTION_KEY is not a valid Fernet key — device secrets will be stored unencrypted")
            encryption_key = None
    else:
        notes.append("ENCRYPTION_KEY is empty — device secrets will be stored unencrypted")

    db_raw = _text("DATABASE_PATH", "data/devbot.db")
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = ROOT_DIR / db_path

    sync_commands = _text("SYNC_COMMANDS", "always").lower()
    if sync_commands not in {"always", "guild", "global", "off"}:
        notes.append(f"SYNC_COMMANDS={sync_commands!r} is unknown — falling back to 'always'")
        sync_commands = "always"

    log_level = _text("LOG_LEVEL", "INFO").upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        log_level = "INFO"

    settings = Settings(
        discord_token=token,
        dev_id=dev_id,
        guild_id=guild_id,
        epic_client_id=epic_client_id,
        epic_client_secret=_text("EPIC_CLIENT_SECRET"),
        encryption_key=encryption_key,
        github_token=_text("GITHUB_TOKEN") or None,
        support_server_invite=_text("SUPPORT_SERVER_INVITE") or None,
        login_webhook_url=_text("LOGIN_WEBHOOK_URL") or None,
        auto_research_webhook_url=_text("AUTO_RESEARCH_WEBHOOK_URL") or None,
        database_path=db_path,
        sync_commands=sync_commands,
        auto_research_minutes=max(1, _int("AUTO_RESEARCH_INTERVAL_MINUTES", 30)),
        max_accounts=max(1, _int("MAX_SAVED_ACCOUNTS", 5)),
        support_autosetup=_bool("SUPPORT_AUTOSETUP", True),
        log_level=log_level,
        default_theme_color=_text("DEFAULT_THEME_COLOR", "EAD7A7").lstrip("#"),
        warnings=tuple(notes),
    )

    if problems:
        raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(problems))
    return settings

"""Async SQLite persistence: linked accounts, whitelist, auto-research enrollment, settings."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from .crypto import SecretStore
from .models import StoredAuth

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    user_id          INTEGER PRIMARY KEY,
    auths            TEXT NOT NULL DEFAULT '[]',
    active_account_id TEXT
);

CREATE TABLE IF NOT EXISTS whitelist (
    user_id  INTEGER PRIMARY KEY,
    added_by INTEGER,
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auto_research (
    user_id    INTEGER PRIMARY KEY,
    enabled    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

WHITELIST_MODE_KEY = "whitelist_enabled"


class DatabaseError(RuntimeError):
    """Unexpected storage failure."""


class Database:
    """Single-connection SQLite repository guarded by an asyncio lock."""

    def __init__(self, path: Path, cipher: SecretStore | None = None) -> None:
        self._path = Path(path)
        self._cipher = cipher or SecretStore(None)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise DatabaseError("Database.connect() has not been awaited")
        return self._conn

    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()
        log.info("SQLite ready at %s", self._path)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    # ------------------------------------------------------------------ settings
    async def get_setting(self, key: str, default: str | None = None) -> str | None:
        async with self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
        return row["value"] if row else default

    async def set_setting(self, key: str, value: str) -> None:
        async with self._lock:
            await self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            await self.conn.commit()

    # ------------------------------------------------------------------ accounts
    async def _load_auths(self, user_id: int) -> tuple[list[StoredAuth], str | None]:
        async with self.conn.execute(
            "SELECT auths, active_account_id FROM accounts WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return [], None
        try:
            raw = json.loads(row["auths"] or "[]")
        except json.JSONDecodeError:
            log.warning("Corrupt auths JSON for user %s — resetting", user_id)
            raw = []
        auths: list[StoredAuth] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            try:
                item = StoredAuth.from_dict(entry)
                item.secret = self._cipher.open(item.secret)
            except Exception as exc:
                log.warning("Skipping unreadable saved account for user %s: %s", user_id, exc)
                continue
            auths.append(item)
        return auths, row["active_account_id"]

    async def _write_auths(self, user_id: int, auths: list[StoredAuth], active_account_id: str | None) -> None:
        payload = []
        for auth in auths:
            item = auth.to_dict()
            item["secret"] = self._cipher.seal(auth.secret)
            payload.append(item)
        await self.conn.execute(
            "INSERT INTO accounts (user_id, auths, active_account_id) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET auths = excluded.auths, active_account_id = excluded.active_account_id",
            (user_id, json.dumps(payload, separators=(",", ":")), active_account_id),
        )
        await self.conn.commit()

    async def get_auths(self, user_id: int) -> list[StoredAuth]:
        auths, _ = await self._load_auths(user_id)
        return auths

    async def get_active_account_id(self, user_id: int) -> str | None:
        _, active = await self._load_auths(user_id)
        return active

    async def save_auth(self, user_id: int, auth: StoredAuth) -> StoredAuth:
        async with self._lock:
            auths, _ = await self._load_auths(user_id)
            auths = [a for a in auths if a.account_id != auth.account_id]
            auths.append(auth)
            await self._write_auths(user_id, auths, auth.account_id)
        return auth

    async def remove_auths(self, user_id: int, account_ids: list[str]) -> list[StoredAuth]:
        wanted = set(account_ids)
        async with self._lock:
            auths, active = await self._load_auths(user_id)
            removed = [a for a in auths if a.account_id in wanted]
            remaining = [a for a in auths if a.account_id not in wanted]
            new_active = active if active in {a.account_id for a in remaining} else None
            if new_active is None and remaining:
                new_active = remaining[0].account_id
            await self._write_auths(user_id, remaining, new_active)
        return removed

    async def set_active_account(self, user_id: int, account_id: str) -> bool:
        async with self._lock:
            auths, _ = await self._load_auths(user_id)
            if account_id not in {a.account_id for a in auths}:
                return False
            await self._write_auths(user_id, auths, account_id)
            return True

    # ------------------------------------------------------------------ whitelist
    async def whitelist_mode_enabled(self) -> bool:
        return (await self.get_setting(WHITELIST_MODE_KEY, "0")) == "1"

    async def set_whitelist_mode(self, enabled: bool) -> None:
        await self.set_setting(WHITELIST_MODE_KEY, "1" if enabled else "0")

    async def is_whitelisted(self, user_id: int) -> bool:
        async with self.conn.execute("SELECT 1 FROM whitelist WHERE user_id = ?", (user_id,)) as cursor:
            return await cursor.fetchone() is not None

    async def whitelist_add(self, user_id: int, added_by: int) -> bool:
        async with self._lock:
            cursor = await self.conn.execute(
                "INSERT OR IGNORE INTO whitelist (user_id, added_by, added_at) VALUES (?, ?, ?)",
                (user_id, added_by, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            await self.conn.commit()
            return cursor.rowcount > 0

    async def whitelist_remove(self, user_id: int) -> bool:
        async with self._lock:
            cursor = await self.conn.execute("DELETE FROM whitelist WHERE user_id = ?", (user_id,))
            await self.conn.commit()
            return cursor.rowcount > 0

    async def whitelist_list(self) -> list[int]:
        async with self.conn.execute("SELECT user_id FROM whitelist ORDER BY user_id") as cursor:
            rows = await cursor.fetchall()
        return [int(row["user_id"]) for row in rows]

    # ------------------------------------------------------------------ auto research
    async def auto_research_set(self, user_id: int, enabled: bool) -> None:
        async with self._lock:
            await self.conn.execute(
                "INSERT INTO auto_research (user_id, enabled, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET enabled = excluded.enabled",
                (user_id, 1 if enabled else 0, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            await self.conn.commit()

    async def auto_research_is_enabled(self, user_id: int) -> bool:
        async with self.conn.execute(
            "SELECT enabled FROM auto_research WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return bool(row and row["enabled"])

    async def auto_research_users(self) -> list[int]:
        async with self.conn.execute("SELECT user_id FROM auto_research WHERE enabled = 1 ORDER BY user_id") as cursor:
            rows = await cursor.fetchall()
        return [int(row["user_id"]) for row in rows]

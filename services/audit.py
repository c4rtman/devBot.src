"""Webhook audit logging for logins / logouts and the auto-research digest."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp

log = logging.getLogger(__name__)


def _webhook_payload(embeds: list[dict[str, Any]], username: str | None, avatar_url: str | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"embeds": embeds[:10], "allowed_mentions": {"parse": []}}
    if username:
        payload["username"] = username[:80]
    if avatar_url:
        payload["avatar_url"] = avatar_url
    return payload


async def send_webhook(
    url: str | None,
    *,
    embeds: list[dict[str, Any]] | list[Any],
    session: aiohttp.ClientSession | None = None,
    username: str | None = None,
    avatar_url: str | None = None,
    timeout: float = 15.0,
) -> bool:
    """POST embeds to a Discord webhook URL. Never raises — returns success."""
    if not url:
        return False
    embed_dicts: list[dict[str, Any]] = []
    for embed in embeds:
        embed_dicts.append(embed.to_dict() if hasattr(embed, "to_dict") else embed)

    owns = session is None
    if owns:
        session = aiohttp.ClientSession()
    try:
        assert session is not None
        async with session.post(
            url,
            json=_webhook_payload(embed_dicts, username, avatar_url),
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            if response.status >= 300:
                body = (await response.text())[:300]
                log.warning("Webhook %s returned %s: %s", url.split("/api/")[0], response.status, body)
                return False
            return True
    except Exception as exc:  # network failure must never break a user flow
        log.warning("Webhook delivery failed: %s", exc)
        return False
    finally:
        if owns:
            await session.close()

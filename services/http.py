"""Handy helpers for aiohttp JSON calls to non-Epic services (fortnite-api.com)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

log = logging.getLogger(__name__)


class HttpJsonError(RuntimeError):
    def __init__(self, status: int, url: str, message: str = "") -> None:
        self.status = status
        self.url = url
        super().__init__(message or f"HTTP {status} for {url}")


async def get_json(
    session: aiohttp.ClientSession,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> Any:
    """GET a JSON document or raise :class:`HttpJsonError` / ``aiohttp.ClientError``."""
    request_headers = {"Accept": "application/json", "User-Agent": "devBot/3.0"}
    if headers:
        request_headers.update(headers)
    try:
        async with session.get(
            url, params=params, headers=request_headers, timeout=aiohttp.ClientTimeout(total=timeout)
        ) as response:
            text = await response.text()
            if response.status >= 400:
                raise HttpJsonError(response.status, url, text[:300])
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                raise HttpJsonError(response.status, url, "Response was not JSON") from exc
    except asyncio.TimeoutError as exc:
        raise HttpJsonError(408, url, "Timed out") from exc


async def get_bytes(
    session: aiohttp.ClientSession,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> bytes:
    request_headers = {"User-Agent": "devBot/3.0"}
    if headers:
        request_headers.update(headers)
    try:
        async with session.get(url, headers=request_headers, timeout=aiohttp.ClientTimeout(total=timeout)) as response:
            if response.status >= 400:
                raise HttpJsonError(response.status, url)
            return await response.read()
    except asyncio.TimeoutError as exc:
        raise HttpJsonError(408, url, "Timed out") from exc

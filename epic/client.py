"""Async Epic Games HTTP client — one method per endpoint devBot needs."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import quote, urlencode

import aiohttp

from ..config import Settings
from ..constants import DEFAULT_EPIC_CLIENT_ID
from .endpoints import ENDPOINTS, EpicEndpoints
from .errors import EpicGamesAPIError

log = logging.getLogger(__name__)

STALE_REVISION = "errors.com.epicgames.social.party.stale_revision"


class EpicClient:
    """Thin, typed wrapper around Epic's public / Fortnite services."""

    def __init__(
        self,
        settings: Settings,
        *,
        session: aiohttp.ClientSession | None = None,
        endpoints: EpicEndpoints | None = None,
    ) -> None:
        self._settings = settings
        self._endpoints = endpoints or ENDPOINTS
        self._session = session
        self._owns_session = session is None
        self.client_id = settings.epic_client_id or DEFAULT_EPIC_CLIENT_ID

    # ------------------------------------------------------------------ transport
    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=30, connect=10)
            self._session = aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": "devBot/3.0"})
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        if self._session is not None and self._owns_session and not self._session.closed:
            await self._session.close()

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        form: dict[str, Any] | None = None,
        token: str | None = None,
    ) -> Any:
        session = await self._ensure_session()
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        if token:
            request_headers["Authorization"] = f"Bearer {token}"

        kwargs: dict[str, Any] = {"headers": request_headers}
        if params:
            kwargs["params"] = {k: str(v) for k, v in params.items()}
        if json_body is not None:
            kwargs["json"] = json_body
        if form is not None:
            kwargs["data"] = form

        try:
            async with session.request(method, url, **kwargs) as response:
                raw = await response.text()
                payload: Any = None
                if raw:
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        payload = raw
                if response.status >= 400:
                    raise EpicGamesAPIError.from_response(method, url, response.status, payload)
                return payload
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise EpicGamesAPIError(
                method=method,
                url=url,
                code="network_error",
                message=f"Could not reach Epic Games: {exc.__class__.__name__}",
            ) from exc

    # ------------------------------------------------------------------ OAuth
    async def create_oauth_data(self, client_token: str | None, grant: dict[str, str]) -> dict[str, Any]:
        token = client_token or self._settings.epic_basic_token
        return await self._request(
            "POST",
            self._endpoints.oauth_token,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"basic {token}",
            },
            form=dict(grant),
        )

    async def create_device_auth(self, access_token: str, account_id: str) -> dict[str, str]:
        payload = await self._request(
            "POST",
            f"{self._endpoints.oauth_device_auth}/{account_id}/deviceAuth",
            token=access_token,
            json_body={},
        )
        return {
            "account_id": payload["accountId"],
            "device_id": payload["deviceId"],
            "secret": payload["secret"],
        }

    async def create_exchange_code(self, access_token: str) -> str:
        payload = await self._request("GET", self._endpoints.oauth_exchange, token=access_token)
        return payload["code"]

    async def verify_session(self, access_token: str) -> dict[str, Any]:
        return await self._request("GET", self._endpoints.oauth_verify, token=access_token)

    # ------------------------------------------------------------------ account
    async def get_account_by_id(self, access_token: str, account_id: str) -> dict[str, Any]:
        return await self._request("GET", f"{self._endpoints.account_by_id}/{account_id}", token=access_token)

    async def get_account_by_display_name(self, access_token: str, display_name: str) -> dict[str, Any] | None:
        try:
            return await self._request(
                "GET",
                f"{self._endpoints.account_display_name}/{quote(display_name, safe='')}",
                token=access_token,
            )
        except EpicGamesAPIError as exc:
            if exc.status == 404 or exc.code == "errors.com.epicgames.account.account_not_found":
                return None
            raise

    async def get_accounts_by_ids(self, access_token: str, account_ids: list[str]) -> list[dict[str, Any]]:
        if not account_ids:
            return []
        params = [("accountId", account_id) for account_id in account_ids]
        query = urlencode(params)
        url = f"{self._endpoints.accounts_by_id}?{query}"
        return await self._request("GET", url, token=access_token)

    async def get_avatar_id(self, access_token: str, account_id: str) -> str | None:
        payload = await self._request(
            "GET",
            self._endpoints.account_avatars,
            token=access_token,
            params={"accountIds": account_id},
        )
        if isinstance(payload, list) and payload:
            avatar_id = payload[0].get("avatarId") or ""
            return avatar_id.replace("AthenaCharacter:", "")
        return None

    # ------------------------------------------------------------------ Caldera
    async def caldera_request(self, account_id: str, exchange_code: str) -> dict[str, Any]:
        body = {
            "account_id": account_id,
            "exchange_code": exchange_code,
            "test_mode": False,
            "epic_app": "fortnite",
            "nvidia": False,
        }
        return await self._request("POST", self._endpoints.caldera, json_body=body)

    # ------------------------------------------------------------------ MCP
    async def compose_mcp(
        self,
        access_token: str,
        account_id: str,
        profile_id: str,
        operation: str,
        payload: dict[str, Any] | None = None,
        route: str = "client",
    ) -> dict[str, Any]:
        route = route if route in {"client", "dedicated_server", "public"} else "client"
        url = f"{self._endpoints.mcp}/{account_id}/{route}/{operation}"
        return await self._request(
            "POST",
            url,
            token=access_token,
            params={"profileId": profile_id},
            json_body=payload if payload is not None else {},
        )

    # ------------------------------------------------------------------ world info
    async def get_world_info(self, access_token: str, language: str = "en") -> dict[str, Any]:
        return await self._request(
            "GET",
            self._endpoints.world_info,
            token=access_token,
            headers={"X-EpicGames-Language": language},
        )

    # ------------------------------------------------------------------ party
    async def get_party(self, access_token: str, account_id: str) -> dict[str, Any]:
        return await self._request("GET", f"{self._endpoints.party}/user/{account_id}", token=access_token)

    async def send_party_patch(
        self, access_token: str, account_id: str, party_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"{self._endpoints.party}/parties/{party_id}/members/{account_id}/meta",
            token=access_token,
            json_body=body,
        )

    async def patch_party_meta(
        self,
        access_token: str,
        account_id: str,
        party_id: str,
        update: dict[str, str],
        revision: int = 1,
    ) -> dict[str, Any]:
        """PATCH party member meta and transparently retry once on ``stale_revision``."""
        body = {"delete": [], "revision": revision, "update": update}
        try:
            return await self.send_party_patch(access_token, account_id, party_id, body)
        except EpicGamesAPIError as exc:
            if exc.code != STALE_REVISION:
                raise
            retry_revision = revision + 1
            if len(exc.message_vars) > 1:
                try:
                    retry_revision = int(exc.message_vars[1])
                except (TypeError, ValueError):
                    retry_revision = revision + 1
            body["revision"] = retry_revision
            return await self.send_party_patch(access_token, account_id, party_id, body)

    async def delete_party_member(self, access_token: str, account_id: str, party_id: str) -> Any:
        return await self._request(
            "DELETE",
            f"{self._endpoints.party}/parties/{party_id}/members/{account_id}",
            token=access_token,
        )

    # ------------------------------------------------------------------ friends
    async def add_friend(self, access_token: str, account_id: str, friend_id: str) -> None:
        await self._request(
            "POST", f"{self._endpoints.friends}/{account_id}/friends/{friend_id}", token=access_token, json_body={}
        )

    async def remove_friend(self, access_token: str, account_id: str, friend_id: str) -> None:
        await self._request("DELETE", f"{self._endpoints.friends}/{account_id}/friends/{friend_id}", token=access_token)

    async def remove_all_friends(self, access_token: str, account_id: str) -> None:
        await self._request("DELETE", f"{self._endpoints.friends}/{account_id}/friends", token=access_token)

    async def get_incoming_requests(self, access_token: str, account_id: str) -> list[dict[str, Any]]:
        return await self._request("GET", f"{self._endpoints.friends}/{account_id}/incoming", token=access_token)

    async def get_outgoing_requests(self, access_token: str, account_id: str) -> list[dict[str, Any]]:
        return await self._request("GET", f"{self._endpoints.friends}/{account_id}/outgoing", token=access_token)

    async def get_blocklist(self, access_token: str, account_id: str) -> list[dict[str, Any]]:
        return await self._request("GET", f"{self._endpoints.friends}/{account_id}/blocklist", token=access_token)

    async def unblock_user(self, access_token: str, account_id: str, user_id: str) -> None:
        await self._request("DELETE", f"{self._endpoints.friends}/{account_id}/blocklist/{user_id}", token=access_token)

    async def get_friends_summary(self, access_token: str, account_id: str) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"{self._endpoints.friends}/{account_id}/summary",
            token=access_token,
            params={"displayNames": "true"},
        )

    # ------------------------------------------------------------------ discovery
    async def send_favorite(self, access_token: str, account_id: str, playlist_id: str) -> Any:
        return await self._request(
            "POST",
            f"{self._endpoints.discovery}/links/favorites/{account_id}/{playlist_id}",
            token=access_token,
            json_body={},
        )

    async def get_mnemonic_meta(self, access_token: str, mnemonic: str) -> dict[str, Any]:
        return await self._request("GET", f"{self._endpoints.mnemonic}/{mnemonic}", token=access_token)

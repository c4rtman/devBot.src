"""Account linking: authorization-code login, device-auth bearers, saved-account CRUD."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..config import Settings
from ..constants import oauth_login_url, oauth_switch_url
from ..database import Database, StoredAuth
from ..epic import EpicClient, EpicGamesAPIError
from ..errors import (
    AccountLimitError,
    AlreadyLoggedInError,
    AuthCodeExpiredError,
    BotError,
    InvalidAuthCodeError,
    NotLoggedInError,
)
from .cosmetics import cosmetic_icon_url

log = logging.getLogger(__name__)

DEFAULT_OUTFIT = "CID_001_Athena_Commando_F_Default"


@dataclass(slots=True, frozen=True)
class BearerAuth:
    """A short-lived OAuth access token for one linked account."""

    account_id: str
    access_token: str
    display_name: str


class AccountService:
    def __init__(self, db: Database, epic: EpicClient, settings: Settings) -> None:
        self._db = db
        self._epic = epic
        self._settings = settings

    # ------------------------------------------------------------------ URLs
    @property
    def client_id(self) -> str:
        return self._epic.client_id

    def login_url(self) -> str:
        return oauth_login_url(self.client_id)

    def switch_url(self) -> str:
        return oauth_switch_url(self.client_id)

    # ------------------------------------------------------------------ linking
    async def login_with_code(self, user_id: int, raw_code: str) -> tuple[StoredAuth, dict]:
        code = raw_code.strip()
        if len(code) != 32 or any(ch.isspace() for ch in code):
            raise InvalidAuthCodeError(
                "Authorization codes are 32 characters with no spaces. Copy the `authorizationCode` "
                "value again and paste it without anything else."
            )

        try:
            oauth = await self._epic.create_oauth_data(
                None, {"grant_type": "authorization_code", "code": code}
            )
        except EpicGamesAPIError as exc:
            if exc.code in {"invalid_grant", "errors.com.epicgames.common.oauth.invalid_grant"} or exc.status in {400, 401}:
                raise InvalidAuthCodeError() from exc
            raise

        account_id = str(oauth["account_id"])
        display_name = str(oauth.get("displayName") or "Unknown")
        access_token = str(oauth["access_token"])

        existing = await self._db.get_auths(user_id)
        if len(existing) >= self._settings.max_accounts:
            raise AccountLimitError(
                f"You already have {self._settings.max_accounts} accounts saved. "
                "Remove one with `/logout` before adding another."
            )
        if any(account.account_id == account_id for account in existing):
            raise AlreadyLoggedInError(f"**{display_name}** is already linked and working.")

        try:
            device = await self._epic.create_device_auth(access_token, account_id)
        except EpicGamesAPIError as exc:
            raise BotError(
                "Epic did not return the device data needed to save this login. Try `/login` again.",
                title="Login could not be saved",
            ) from exc

        stored = StoredAuth(
            account_id=str(device["account_id"]),
            device_id=str(device["device_id"]),
            secret=str(device["secret"]),
            display_name=display_name,
        )
        await self._db.save_auth(user_id, stored)
        return stored, oauth

    async def bearer(self, user_id: int, account_id: str | None = None) -> BearerAuth:
        """Resolve a fresh access token for the user's active (or chosen) account."""
        auths = await self._db.get_auths(user_id)
        if not auths:
            raise NotLoggedInError()
        target = account_id or await self._db.get_active_account_id(user_id) or auths[0].account_id
        stored = next((a for a in auths if a.account_id == target), None)
        if stored is None:
            raise NotLoggedInError("That account isn't linked. Use `/switch-accounts` or `/login`.")

        try:
            oauth = await self._epic.create_oauth_data(
                None,
                {
                    "grant_type": "device_auth",
                    "account_id": stored.account_id,
                    "device_id": stored.device_id,
                    "secret": stored.secret,
                },
            )
        except EpicGamesAPIError as exc:
            if exc.code in {"invalid_grant", "errors.com.epicgames.account.invalid_account_credentials"} or exc.status in {400, 401}:
                raise AuthCodeExpiredError(
                    f"Epic no longer accepts the saved login for **{stored.display_name}**. "
                    "Remove it with `/logout` and link the account again with `/login`."
                ) from exc
            raise

        return BearerAuth(
            account_id=str(oauth.get("account_id") or stored.account_id),
            access_token=str(oauth["access_token"]),
            display_name=str(oauth.get("displayName") or stored.display_name),
        )

    # ------------------------------------------------------------------ saved accounts
    async def accounts(self, user_id: int) -> list[StoredAuth]:
        return await self._db.get_auths(user_id)

    async def active_account_id(self, user_id: int) -> str | None:
        return await self._db.get_active_account_id(user_id)

    async def remove_accounts(self, user_id: int, account_ids: list[str]) -> list[StoredAuth]:
        auths = await self._db.get_auths(user_id)
        if not auths:
            raise NotLoggedInError("You are not logged into any accounts.")
        removed = await self._db.remove_auths(user_id, account_ids)
        if not removed:
            raise NotLoggedInError("None of those accounts are linked.")
        return removed

    async def switch_account(self, user_id: int, account_id: str) -> StoredAuth:
        auths = await self._db.get_auths(user_id)
        target = next((a for a in auths if a.account_id == account_id), None)
        if target is None:
            raise NotLoggedInError("That account isn't linked.")
        await self._db.set_active_account(user_id, account_id)
        return target

    # ------------------------------------------------------------------ cosmetics
    async def avatar_url(self, bearer: BearerAuth) -> str:
        """The account's current outfit icon (falls back to the default skin)."""
        try:
            avatar_id = await self._epic.get_avatar_id(bearer.access_token, bearer.account_id)
        except EpicGamesAPIError:
            avatar_id = None
        return cosmetic_icon_url(avatar_id or DEFAULT_OUTFIT)

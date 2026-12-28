"""Epic friends: send/remove requests and the bulk Manage Friends panel."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import Color, Emojis
from ...epic import EpicGamesAPIError
from ...errors import BotError
from ...ui import success, themed
from ...views import FriendsPanelView

if TYPE_CHECKING:
    from ...bot import DevBot


class FriendsCog(commands.Cog, name="dev-friends"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    async def _resolve(self, access_token: str, username: str) -> dict:
        account = await self.bot.epic.get_account_by_display_name(access_token, username)
        if not account:
            raise BotError(f"No Epic account matches **{username}**.", title="Player Not Found")
        return account

    @app_commands.command(name="friend", description="Send an Epic Games friend request by display name.")
    @app_commands.describe(username="Exact Epic display name (3–16 characters).")
    async def friend(self, interaction: discord.Interaction, username: app_commands.Range[str, 3, 16]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        account = await self._resolve(bearer.access_token, username)
        target_name = account.get("displayName") or username
        if account.get("id") == bearer.account_id:
            raise BotError("You can't add yourself.", title="That's You")
        try:
            await self.bot.epic.add_friend(bearer.access_token, bearer.account_id, account["id"])
        except EpicGamesAPIError as exc:
            code = exc.code or ""
            if code.endswith("friends.duplicate_friendship"):
                raise BotError(f"**{target_name}** is already on your friends list.", title="Already Friends") from exc
            if code.endswith("friends.friend_request_already_sent"):
                raise BotError(
                    f"You already sent **{target_name}** a friend request.", title="Request Already Sent"
                ) from exc
            if code.endswith("friends.incoming_friendships_limit_exceeded"):
                raise BotError(
                    f"**{target_name}** has too many incoming friend requests right now.", title="Their List Is Full"
                ) from exc
            raise
        embed = success(
            self.bot, f"{Emojis.CHECK} Friend Request Sent", f"**{target_name}** will see your request in Fortnite."
        )
        embed.set_author(name=bearer.display_name)
        await interaction.edit_original_response(embed=embed)

    @app_commands.command(name="unfriend", description="Remove someone from your Epic Games friends list.")
    @app_commands.describe(username="Exact Epic display name (3–16 characters).")
    async def unfriend(self, interaction: discord.Interaction, username: app_commands.Range[str, 3, 16]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        account = await self._resolve(bearer.access_token, username)
        target_name = account.get("displayName") or username
        try:
            await self.bot.epic.remove_friend(bearer.access_token, bearer.account_id, account["id"])
        except EpicGamesAPIError as exc:
            if (exc.code or "").endswith("friends.friendship_not_found"):
                raise BotError(
                    f"**{target_name}** isn't on your friends list.", title="Not Friends"
                ) from exc
            raise
        embed = success(
            self.bot, f"{Emojis.CHECK} Friend Removed", f"**{target_name}** was removed from your friends list."
        )
        embed.set_author(name=bearer.display_name)
        await interaction.edit_original_response(embed=embed)

    @app_commands.command(name="manage-friends", description="Bulk-manage friend requests, friends and your blocklist.")
    async def manage_friends(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        embed = themed(
            self.bot,
            "Manage Friends",
            "Pick a bulk action from the dropdown, then press **Confirm**.\n\n"
            "• **Accept All** — accept every incoming request\n"
            "• **Cancel All** — cancel every outgoing request\n"
            "• **Reject All** — reject every incoming request\n"
            "• **Remove All** — remove every friend\n"
            "• **Unblock All** — clear your blocklist",
            color=Color.BLUE,
        )
        embed.set_author(name=bearer.display_name)
        embed.set_footer(text=f"Signed in as {bearer.display_name} • devBot")
        await interaction.edit_original_response(
            embed=embed, view=FriendsPanelView(interaction.user.id, bearer.display_name)
        )


async def setup(bot: DevBot) -> None:
    await bot.add_cog(FriendsCog(bot))

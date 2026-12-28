"""Discord UI components for login, account management and the friends panel."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands

from .checks import require_whitelisted, whitelist_gate
from .constants import Color, Emojis, oauth_login_url
from .ui import error, login_embed, success, themed

if TYPE_CHECKING:
    from .bot import DevBot

log = logging.getLogger(__name__)

FRIEND_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("acceptAll", "Accept All", "Accept every incoming friend request"),
    ("cancelAll", "Cancel All", "Cancel every outgoing friend request"),
    ("rejectAll", "Reject All", "Reject every incoming friend request"),
    ("removeAll", "Remove All", "Remove every friend"),
    ("unblockAll", "Unblock All", "Unblock every blocked user"),
)


async def respond_with_error(interaction: discord.Interaction, exc: BaseException) -> None:
    """Send a friendly error embed for any component/modal/command failure."""
    bot: DevBot = interaction.client  # type: ignore[assignment]
    from .bot import describe_error  # local import to avoid a cycle

    title, message, color = describe_error(exc)
    embed = error(bot, title, message)
    if color is not None:
        embed.color = color
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except discord.HTTPException:
        log.debug("Could not deliver error response", exc_info=True)


class AuthModal(discord.ui.Modal, title="Link your Epic Games account"):
    code: discord.ui.TextInput = discord.ui.TextInput(
        label="Authorization code",
        placeholder="Paste the 32-character code here",
        min_length=32,
        max_length=32,
        style=discord.TextStyle.short,
    )

    def __init__(self, bot: DevBot) -> None:
        super().__init__(timeout=180)
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await require_whitelisted(interaction)
            await interaction.response.defer(ephemeral=True, thinking=True)
            auth, oauth = await self.bot.accounts.login_with_code(interaction.user.id, str(self.code.value))
            embed = login_embed(
                self.bot,
                f"{Emojis.CHECK} Account Linked",
                f"**{auth.display_name}** is now connected to devBot.\n"
                f"Use `/profile stw`, `/vbucks`, `/locker` and the rest of the suite right away.",
            )
            embed.color = Color.GREEN
            embed.add_field(name="Account ID", value=f"`{auth.account_id}`", inline=False)
            embed.add_field(name="Saved accounts", value=f"`{len(await self.bot.accounts.accounts(interaction.user.id))}`", inline=True)
            embed.set_author(name=auth.display_name)
            await interaction.followup.send(embed=embed, ephemeral=True)
            await self.bot.audit_login(interaction.user, auth, oauth)
        except Exception as exc:  # noqa: BLE001 - central component error boundary
            await respond_with_error(interaction, exc)


class LoginView(discord.ui.View):
    """Persistent login card: Epic login link + authorization-code button."""

    def __init__(self, client_id: str) -> None:
        super().__init__(timeout=None)
        self.add_item(
            discord.ui.Button(
                label="Open Epic Login",
                style=discord.ButtonStyle.link,
                url=oauth_login_url(client_id),
                row=0,
                emoji="🔗",
            )
        )
        submit: discord.ui.Button = discord.ui.Button(
            label="Submit Code", style=discord.ButtonStyle.primary, custom_id="devbot:login:submit", row=0, emoji="🔐"
        )
        submit.callback = self._submit  # type: ignore[method-assign]
        self.add_item(submit)

    async def _submit(self, interaction: discord.Interaction) -> None:
        bot: DevBot = interaction.client  # type: ignore[assignment]
        try:
            await require_whitelisted(interaction)
            await interaction.response.send_modal(AuthModal(bot))
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


class LogoutSelect(discord.ui.Select):
    def __init__(self, accounts: list[Any]) -> None:
        options = [
            discord.SelectOption(
                label=account.display_name[:100],
                value=account.account_id,
                description=f"Account ID: {account.account_id}"[:100],
                emoji="🚪",
            )
            for account in accounts[:25]
        ]
        super().__init__(placeholder="Choose an account to unlink…", min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: DevBot = interaction.client  # type: ignore[assignment]
        try:
            await require_whitelisted(interaction)
            if not await whitelist_gate(bot, interaction):
                return
            await interaction.response.defer(ephemeral=True, thinking=True)
            removed = await bot.accounts.remove_accounts(interaction.user.id, [self.values[0]])
            account = removed[0]
            remaining = await bot.accounts.accounts(interaction.user.id)
            embed = themed(
                bot,
                f"{Emojis.CHECK} Account Unlinked",
                f"**{account.display_name}** was removed from your saved accounts.\n"
                f"You now have **{len(remaining)}** linked account(s).",
            )
            if remaining:
                await interaction.edit_original_response(
                    embed=embed,
                    view=LogoutView(remaining, interaction.user.id),
                )
            else:
                await interaction.edit_original_response(embed=embed, view=None)
            await bot.audit_logout(interaction.user, account, "Unlinked via /logout")
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


class LogoutView(discord.ui.View):
    def __init__(self, accounts: list[Any], owner_id: int) -> None:
        super().__init__(timeout=300)
        self.owner_id = owner_id
        self.add_item(LogoutSelect(accounts))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=error(interaction.client, "Not your menu", "Run `/logout` yourself to manage your accounts."),
                ephemeral=True,
            )
            return False
        return True


class SwitchSelect(discord.ui.Select):
    def __init__(self, accounts: list[Any], active_id: str | None) -> None:
        options = [
            discord.SelectOption(
                label=account.display_name[:100],
                value=account.account_id,
                description=("Currently active • " if account.account_id == active_id else "Account ID: ")
                + account.account_id,
                emoji="⭐" if account.account_id == active_id else "👤",
                default=account.account_id == active_id,
            )
            for account in accounts[:25]
        ]
        super().__init__(placeholder="Switch the active account…", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: DevBot = interaction.client  # type: ignore[assignment]
        try:
            await require_whitelisted(interaction)
            await interaction.response.defer(ephemeral=True, thinking=True)
            target = await bot.accounts.switch_account(interaction.user.id, self.values[0])
            embed = themed(
                bot,
                f"{Emojis.CHECK} Active Account Switched",
                f"All commands now use **{target.display_name}**.",
            )
            embed.add_field(name="Account ID", value=f"`{target.account_id}`")
            embed.set_author(name=target.display_name)
            await interaction.edit_original_response(embed=embed, view=None)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


class SwitchView(discord.ui.View):
    def __init__(self, accounts: list[Any], active_id: str | None, owner_id: int) -> None:
        super().__init__(timeout=300)
        self.owner_id = owner_id
        self.add_item(SwitchSelect(accounts, active_id))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=error(interaction.client, "Not your menu", "Run `/switch-accounts` yourself."),
                ephemeral=True,
            )
            return False
        return True


class FriendActionSelect(discord.ui.Select):
    def __init__(self, parent: "FriendsPanelView") -> None:
        self.parent_view = parent
        options = [
            discord.SelectOption(label=label, value=value, description=description)
            for value, label, description in FRIEND_ACTIONS
        ]
        super().__init__(placeholder="Choose a bulk action…", options=options, row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await require_whitelisted(interaction)
            self.parent_view.selected_action = self.values[0]
            self.parent_view.confirm.disabled = False
            await interaction.response.edit_message(view=self.parent_view)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


class FriendsPanelView(discord.ui.View):
    """Bulk friends manager. The select arms an action, Confirm executes it."""

    def __init__(self, owner_id: int, display_name: str) -> None:
        super().__init__(timeout=300)
        self.owner_id = owner_id
        self.display_name = display_name
        self.selected_action: str | None = None
        self.add_item(FriendActionSelect(self))
        self.confirm: discord.ui.Button = discord.ui.Button(
            label="Confirm", style=discord.ButtonStyle.danger, emoji="⚠️", disabled=True, row=1
        )
        self.confirm.callback = self._confirm  # type: ignore[method-assign]
        self.add_item(self.confirm)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=error(interaction.client, "Not your panel", "Run `/manage-friends` yourself."),
                ephemeral=True,
            )
            return False
        return True

    async def _confirm(self, interaction: discord.Interaction) -> None:
        bot: DevBot = interaction.client  # type: ignore[assignment]
        action = self.selected_action
        try:
            await require_whitelisted(interaction)
            if not action:
                await interaction.response.send_message(
                    embed=error(bot, "No action selected", "Pick an option from the dropdown first."), ephemeral=True
                )
                return
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await bot.accounts.bearer(interaction.user.id)
            epic = bot.epic
            affected = 0

            if action == "acceptAll":
                requests = await epic.get_incoming_requests(bearer.access_token, bearer.account_id)
                for entry in requests:
                    friend_id = entry.get("accountId")
                    if friend_id:
                        await epic.add_friend(bearer.access_token, bearer.account_id, friend_id)
                        affected += 1
            elif action == "cancelAll":
                requests = await epic.get_outgoing_requests(bearer.access_token, bearer.account_id)
                for entry in requests:
                    friend_id = entry.get("accountId")
                    if friend_id:
                        await epic.remove_friend(bearer.access_token, bearer.account_id, friend_id)
                        affected += 1
            elif action == "rejectAll":
                requests = await epic.get_incoming_requests(bearer.access_token, bearer.account_id)
                for entry in requests:
                    friend_id = entry.get("accountId")
                    if friend_id:
                        await epic.remove_friend(bearer.access_token, bearer.account_id, friend_id)
                        affected += 1
            elif action == "removeAll":
                summary = await epic.get_friends_summary(bearer.access_token, bearer.account_id)
                affected = len(summary.get("friends") or [])
                await epic.remove_all_friends(bearer.access_token, bearer.account_id)
            elif action == "unblockAll":
                blocked = await epic.get_blocklist(bearer.access_token, bearer.account_id)
                for entry in blocked:
                    blocked_id = entry.get("accountId")
                    if blocked_id:
                        await epic.unblock_user(bearer.access_token, bearer.account_id, blocked_id)
                        affected += 1

            labels = {value: label for value, label, _ in FRIEND_ACTIONS}
            self.selected_action = None
            self.confirm.disabled = True
            embed = success(
                bot,
                f"{Emojis.CHECK} {labels.get(action, action)} Complete",
                f"Processed **{affected}** friend record(s) on **{bearer.display_name}**.",
            )
            await interaction.edit_original_response(embed=embed, view=self)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

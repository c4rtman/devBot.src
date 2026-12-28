"""Account commands: login, logout, switching, account page, who, ping."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import Assets, Color, Emojis, oauth_switch_url
from ...errors import NotLoggedInError
from ...ui import info, login_embed, success, themed
from ...views import LogoutView, SwitchView

if TYPE_CHECKING:
    from ...bot import DevBot


async def account_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Module-level autocomplete (discord.py does not bind these to the cog)."""
    bot: DevBot = interaction.client  # type: ignore[assignment]
    auths = await bot.accounts.accounts(interaction.user.id)
    active = await bot.accounts.active_account_id(interaction.user.id)
    needle = current.lower()
    choices: list[app_commands.Choice[str]] = []
    for auth in auths:
        marker = "★ " if auth.account_id == active else ""
        name = f"{marker}{auth.display_name} • {auth.account_id[:8]}…"
        if needle and needle not in name.lower() and needle not in auth.account_id.lower():
            continue
        choices.append(app_commands.Choice(name=name[:100], value=auth.account_id))
    return choices[:25]


class AccountCog(commands.Cog, name="dev"):
    """Starting point for the /dev command family."""

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------ /login
    @app_commands.command(name="login", description="Link your Epic Games account with devBot.")
    async def login(self, interaction: discord.Interaction) -> None:
        embed = login_embed(
            self.bot,
            "🔐 Link your Epic Games account",
            "**1.** Open the Epic login page with the link below and sign in.\n"
            "**2.** Copy the `authorizationCode` value Epic shows you (32 characters).\n"
            "**3.** Press **Submit Code** and paste it into the box.\n\n"
            f"{Emojis.WARNING} Codes are single-use and expire in a few minutes — never share yours.",
        )
        embed.set_image(url="attachment://authCode.png")
        file = discord.File(Assets.AUTH_CODE, filename="authCode.png")
        await interaction.response.send_message(
            embed=embed, file=file, view=self.bot.login_view, ephemeral=True
        )

    # ------------------------------------------------------------------ /logout
    @app_commands.command(name="logout", description="Unlink one or all Epic Games accounts.")
    @app_commands.describe(account="Pick a saved account, or leave empty to choose from a menu.")
    @app_commands.autocomplete(account=account_autocomplete)
    async def logout(self, interaction: discord.Interaction, account: str | None = None) -> None:
        auths = await self.bot.accounts.accounts(interaction.user.id)
        if not auths:
            raise NotLoggedInError("You are not logged into any accounts.")

        if account:
            target = next(
                (a for a in auths if a.account_id == account or a.display_name.lower() == account.lower()), None
            )
            if target is None:
                raise NotLoggedInError("That account isn't linked. Pick one from the suggestions.")
            await interaction.response.defer(ephemeral=True, thinking=True)
            removed = await self.bot.accounts.remove_accounts(interaction.user.id, [target.account_id])
            remaining = await self.bot.accounts.accounts(interaction.user.id)
            embed = success(
                self.bot,
                f"{Emojis.CHECK} Account Unlinked",
                f"**{removed[0].display_name}** was removed.\nYou now have **{len(remaining)}** linked account(s).",
            )
            await interaction.edit_original_response(embed=embed)
            await self.bot.audit_logout(interaction.user, removed[0], "Unlinked via /logout")
            return

        embed = themed(
            self.bot,
            f"{Emojis.WARNING} Unlink an account",
            f"Select which of your **{len(auths)}** saved account(s) to remove. "
            "This deletes the saved device login from devBot.",
            color=Color.ORANGE,
        )
        await interaction.response.send_message(
            embed=embed, view=LogoutView(auths, interaction.user.id), ephemeral=True
        )

    # ------------------------------------------------------------------ /switch-accounts
    @app_commands.command(name="switch-accounts", description="Switch the Epic account devBot uses for you.")
    @app_commands.describe(account="Pick a saved account, or leave empty to choose from a menu.")
    @app_commands.autocomplete(account=account_autocomplete)
    async def switch_accounts(self, interaction: discord.Interaction, account: str | None = None) -> None:
        auths = await self.bot.accounts.accounts(interaction.user.id)
        if not auths:
            raise NotLoggedInError()
        active = await self.bot.accounts.active_account_id(interaction.user.id)

        if account:
            target = next(
                (a for a in auths if a.account_id == account or a.display_name.lower() == account.lower()), None
            )
            if target is None:
                raise NotLoggedInError("That account isn't linked.")
            await self.bot.accounts.switch_account(interaction.user.id, target.account_id)
            embed = success(
                self.bot, f"{Emojis.CHECK} Active Account Switched", f"All commands now use **{target.display_name}**."
            )
            embed.add_field(name="Account ID", value=f"`{target.account_id}`")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        embed = themed(
            self.bot,
            "Switch Epic Account",
            f"You have **{len(auths)}** linked account(s). Pick the one devBot should use.",
            color=Color.BLUE,
        )
        await interaction.response.send_message(
            embed=embed, view=SwitchView(auths, active, interaction.user.id), ephemeral=True
        )

    # ------------------------------------------------------------------ /account-page
    @app_commands.command(name="account-page", description="Create a one-time link to your Epic account page.")
    async def account_page(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        code = await self.bot.epic.create_exchange_code(bearer.access_token)
        url = "https://www.epicgames.com/id/exchange?exchangeCode=" + code
        embed = themed(
            self.bot,
            "Epic Account Page",
            f"Signed in as **{bearer.display_name}**.\n"
            "Use the button below to open your account page in a browser. "
            "The exchange code works once and expires shortly.",
        )
        view = discord.ui.View(timeout=180)
        view.add_item(discord.ui.Button(label="Open Epic Account Page", style=discord.ButtonStyle.link, url=url, emoji="🌐"))
        await interaction.edit_original_response(embed=embed, view=view)

    # ------------------------------------------------------------------ /who
    @app_commands.command(name="who", description="Show the Epic account devBot is currently using for you.")
    async def who(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(self.bot, description=f"### Hello, {discord.utils.escape_markdown(bearer.display_name)} 👋")
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.set_thumbnail(url=avatar)
        embed.add_field(name="Account ID", value=f"`{bearer.account_id}`", inline=False)
        embed.add_field(name="Saved logins", value=f"`{len(await self.bot.accounts.accounts(interaction.user.id))}` / `{self.bot.settings.max_accounts}`")
        embed.add_field(name="Session", value="Device auth (auto-renews, no password stored)", inline=False)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /ping
    @app_commands.command(name="ping", description="Check devBot's latency and service health.")
    async def ping(self, interaction: discord.Interaction) -> None:
        started = time.perf_counter()
        await interaction.response.defer(thinking=True)
        roundtrip = (time.perf_counter() - started) * 1000
        gateway = self.bot.latency * 1000
        embed = themed(self.bot, f"{Emojis.LOADING} Pong!", "devBot is awake and listening.")
        embed.add_field(name="Gateway", value=f"`{gateway:.0f} ms`", inline=True)
        embed.add_field(name="Round trip", value=f"`{roundtrip:.0f} ms`", inline=True)
        embed.add_field(name="Database", value=f"{Emojis.CHECK} SQLite" if self.bot.db._conn else f"{Emojis.CROSS} Offline", inline=True)
        embed.add_field(name="Whitelist mode", value="🔒 On" if await self.bot.db.whitelist_mode_enabled() else "🌍 Off", inline=True)
        await interaction.edit_original_response(embed=embed)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(AccountCog(bot))

"""Profile pictures, help and developer tooling under ``/dev``."""

from __future__ import annotations

import io
import logging
import re
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...checks import developer_only
from ...constants import Assets, CUSTOM_EMOJIS, Color, Emojis
from ...errors import BotError
from ...services.images import extract_theme_color, hex_to_int, int_to_hex
from ...services.support import SUPPORT_SERVER_NAME, SupportServerService
from ...ui import info, success, themed

if TYPE_CHECKING:
    from ...bot import DevBot

log = logging.getLogger(__name__)
HEX_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")


class DevAdminCog(commands.Cog, name="admin-dev"):
    dev = app_commands.Group(name="dev", description="Developer tools: support server setup, emojis, command sync, theme.")

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------ /pfp
    @app_commands.command(name="pfp", description="Show a Discord user's profile picture — or devBot's own PFP if omitted.")
    @app_commands.describe(user="Whose avatar to show. Leave empty for devBot's profile picture.")
    async def pfp(self, interaction: discord.Interaction, user: discord.User | None = None) -> None:
        target = user or self.bot.user
        if target is None:
            raise BotError("devBot isn't ready yet. Try again in a second.", title="Still Starting")
        is_self = self.bot.user is not None and target.id == self.bot.user.id
        embed = themed(
            self.bot,
            f"{target.display_name}'s Profile Picture",
            "devBot's own avatar — its accent colour themes every embed." if is_self else f"Requested by {interaction.user.mention}.",
        )
        embed.set_image(url=target.display_avatar.with_size(1024).url)
        embed.set_footer(text=f"User ID: {target.id} • devBot /pfp")
        if is_self:
            embed.add_field(name="Theme colour", value=f"`{int_to_hex(self.bot.theme_color)}`", inline=True)
            embed.add_field(name="Accent", value=f"`{int_to_hex(getattr(self.bot, 'theme_color', Color.PORTAL))}`", inline=True)
        files: list[discord.File] = []
        # If the bot still uses its bundled placeholder PFP, attach the local file too.
        if is_self and target.avatar is None and Assets.PFP.exists():
            embed.set_image(url="attachment://pfp.jpg")
            files.append(discord.File(Assets.PFP, filename="pfp.jpg"))
        if is_self:
            embed.add_field(name="Theme accent", value=f"`{int_to_hex(self.bot.theme_color)}`", inline=True)
            embed.add_field(name="How it's used", value="Colours devBot embeds, including `/login`.", inline=True)
        await interaction.response.send_message(embed=embed, files=files)

    # ------------------------------------------------------------------ /help
    @app_commands.command(name="help", description="Show every devBot command and how to get started.")
    async def help_command(self, interaction: discord.Interaction) -> None:
        embed = themed(
            self.bot,
            f"{Emojis.INFO} devBot Help",
            "A modern Python port of the Koex Fortnite utility suite, rebuilt with Save the World tools, "
            "a locker renderer and the Dupe Lab.\n\n**First time?** Run `/login`, then `/who` to confirm your account.",
        )
        if self.bot.user:
            embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        sections = {
            "🔐 Account": "/login • /logout • /switch-accounts • /account-page • /who • /ping",
            "🌍 Save the World": "/profile stw • /stw overview • /stw resources • /stw claim-daily • /accolades • /vbucks • /anticheat",
            "🔬 Research": "/research collect • /research status • /research upgrade • /autoresearch enable|disable|status",
            "🎨 Locker & cosmetics": "/locker text • /locker image • /search • /archive • /ghostequip • /fakelevel • /fakecrownwins",
            "🤝 Friends & party": "/friend • /unfriend • /manage-friends • /leave • /favorite • /playlist-info",
            "🧪 Dupe Lab": "/dupe • /dupe-legacy • /dupefile",
            "🛠 Utility": "/pfp • /composemcp • /help",
            "👑 Developer": "/dev setup • /dev upload-emojis • /dev sync • /dev theme • /whitelist add|remove|start|end|list",
        }
        for name, value in sections.items():
            embed.add_field(name=name, value=value, inline=False)
        embed.set_footer(text="devBot • whitelist mode may limit commands • no presence status by design")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /dev setup
    @dev.command(name="setup", description="Build or remodel the devBot Support server layout, icon and channels.")
    @app_commands.describe(guild_id="Optional server ID. Defaults to GUILD_ID from .env, or the current server.")
    @developer_only()
    async def setup(self, interaction: discord.Interaction, guild_id: str | None = None) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        if guild_id:
            try:
                target_id = int(guild_id.strip())
            except ValueError as exc:
                raise BotError("Server ID must be a number.", title="Invalid Server ID") from exc
        else:
            target_id = self.bot.settings.guild_id or (interaction.guild_id if interaction.guild_id else 0)
        if not target_id:
            raise BotError("Run this inside a server or pass a `guild_id`.", title="No Target Server")

        guild = self.bot.get_guild(target_id)
        if guild is None:
            try:
                guild = await self.bot.fetch_guild(target_id)
            except discord.HTTPException:
                guild = None
        if guild is None:
            client_id = self.bot.user.id if self.bot.user else 0
            invite = SupportServerService.invite_url(client_id, target_id)
            raise BotError(
                f"devBot isn't in server `{target_id}`. Discord doesn't let bots create servers — create a server named "
                f"**{SUPPORT_SERVER_NAME}**, then invite devBot with **Manage Server** permission using:\n{invite}",
                title="Invite devBot First",
            )

        service = SupportServerService(self.bot)
        summary = await service.remodel(guild)
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Support Server Ready — {guild.name}",
            "The devBot Support category and channel layout has been applied, and the server icon uses devBot's PFP.",
        )
        embed.add_field(
            name="Layout",
            value=(
                f"Categories added: **{len(summary.categories_added)}**\n"
                f"Channels added: **{len(summary.channels_added)}**\n"
                f"Existing channels kept: **{summary.existing}**"
            ),
            inline=True,
        )
        embed.add_field(
            name="Identity",
            value=f"Name updated: {'✅' if summary.name_updated else '➖'}\nIcon updated: {'✅' if summary.icon_updated else '➖'}",
            inline=True,
        )
        if summary.channels_added:
            embed.add_field(name="New channels", value=" ".join(summary.channels_added)[:1024], inline=False)
        if summary.errors:
            embed.add_field(
                name=f"{Emojis.WARNING} Needs attention",
                value="\n".join(f"• {err}" for err in summary.errors[:6])[:1024],
                inline=False,
            )
            embed.color = Color.ORANGE
        embed.set_footer(text=f"Server ID {guild.id} • /dev setup")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /dev upload-emojis
    @dev.command(name="upload-emojis", description="Upload the devBot custom emojis (DV_Approve, DV_Deny, DV_Loading, DV_Warning) to the support server.")
    @app_commands.describe(guild_id="Optional server ID. Defaults to GUILD_ID from .env.")
    @developer_only()
    async def upload_emojis(self, interaction: discord.Interaction, guild_id: str | None = None) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        if guild_id:
            try:
                target_id = int(guild_id.strip())
            except ValueError as exc:
                raise BotError("Server ID must be a number.", title="Invalid Server ID") from exc
        else:
            target_id = self.bot.settings.guild_id or 0
        guild = self.bot.get_guild(target_id) if target_id else None
        if target_id and guild is None:
            try:
                guild = await self.bot.fetch_guild(target_id)
            except discord.HTTPException:
                guild = None
        if guild is None:
            raise BotError(
                "Set `GUILD_ID` in `.env` to the server where the emojis should live, or pass `guild_id`.",
                title="No Emoji Server",
            )

        existing = {emoji.name: emoji for emoji in guild.emojis}
        added: list[str] = []
        skipped: list[str] = []
        failed: list[str] = []
        for name, emoji_id, animated in CUSTOM_EMOJIS:
            if name in existing:
                skipped.append(f"{name} (already present)")
                continue
            data: bytes | None = None
            try:
                candidates = [f"https://cdn.discordapp.com/emojis/{emoji_id}.{'gif' if animated else 'png'}"]
                if animated:
                    candidates.append(f"https://cdn.discordapp.com/emojis/{emoji_id}.png")
                for url in candidates:
                    try:
                        async with self.bot.http.get(url) as response:
                            if response.status == 200:
                                data = await response.read()
                                break
                    except Exception:
                        continue
                if data is None:
                    failed.append(f"{name}: could not download source emoji {emoji_id}")
                    continue
                if len(data) > 256 * 1024:
                    failed.append(f"{name}: source image exceeds Discord's 256 KB emoji limit")
                    continue
                await guild.create_custom_emoji(name=name, image=data, reason="devBot emoji setup")
                added.append(name)
            except discord.Forbidden:
                failed.append(f"{name}: missing Manage Expressions permission")
            except discord.HTTPException as exc:
                failed.append(f"{name}: {exc.text or exc}")

        try:
            refreshed = await guild.fetch_emojis()
            Emojis.refresh_from_guild(refreshed)
        except Exception:
            log.debug("Could not refresh emoji cache after upload", exc_info=True)

        embed = success(
            self.bot,
            f"{Emojis.CHECK} Emoji Setup — {guild.name}",
            f"Added **{len(added)}**, already present **{len(skipped)}**, failed **{len(failed)}**.",
        )
        if added:
            embed.add_field(name="Added", value=", ".join(f"`{name}`" for name in added)[:1024], inline=False)
        if skipped:
            embed.add_field(name="Skipped", value=", ".join(skipped)[:1024], inline=False)
        if failed:
            embed.add_field(name=f"{Emojis.WARNING} Failed", value="\n".join(f"• {f}" for f in failed[:6])[:1024], inline=False)
            embed.color = Color.ORANGE
        embed.set_footer(text=f"Live tags: {Emojis.CHECK} {Emojis.CROSS} {Emojis.LOADING} {Emojis.WARNING}")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /dev sync
    @dev.command(name="sync", description="Re-sync devBot's slash commands with Discord.")
    @developer_only()
    async def sync(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        mode = self.bot.settings.sync_mode
        if mode == "off":
            raise BotError("`SYNC_COMMANDS=off` in `.env`. Change it to `always` or run without it.", title="Sync Disabled")
        self.bot._synced = False
        await self.bot._sync_commands()
        if self.bot._synced:
            embed = success(
                self.bot,
                f"{Emojis.CHECK} Commands Synced",
                f"Mode: **{mode}**" + (f" • Guild `{self.bot.settings.guild_id}`" if mode == "guild" else " • Global"),
            )
        else:
            embed = themed(
                self.bot,
                f"{Emojis.WARNING} Sync Failed",
                "Discord rejected the sync or the request failed. Check the bot logs for details.",
                color=Color.ORANGE,
            )
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /dev theme
    @dev.command(name="theme", description="Set the embed accent colour, or re-extract it from devBot's PFP.")
    @app_commands.describe(hex_color="Six-digit hex colour like #9FC8D2. Leave empty to sample devBot's PFP.")
    @developer_only()
    async def theme(self, interaction: discord.Interaction, hex_color: str | None = None) -> None:
        old = self.bot.theme_color
        if hex_color is not None:
            if not HEX_RE.match(hex_color.strip()):
                raise BotError("Colour must be six hex digits, for example `#9FC8D2`.", title="Invalid Colour")
            new = hex_to_int(hex_color.strip())
            source = "manual override"
        else:
            image_bytes: bytes | None = None
            if self.bot.user is not None:
                try:
                    image_bytes = await self.bot.user.display_avatar.with_size(256).read()
                except Exception:
                    image_bytes = None
            if not image_bytes and Assets.PFP.exists():
                image_bytes = Assets.PFP.read_bytes()
            if not image_bytes:
                raise BotError("No PFP image is available to sample.", title="No Image")
            new = extract_theme_color(image_bytes)
            source = "sampled from devBot's profile picture"
        self.bot.theme_color = new
        await self.bot.db.set_setting("theme_color", int_to_hex(new).lstrip("#"))
        embed = themed(
            self.bot,
            f"{Emojis.CHECK} Theme Colour Updated",
            f"`{int_to_hex(old)}` → **`{int_to_hex(new)}`**\nSource: {source}. New embeds use this colour right away.",
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(DevAdminCog(bot))

"""Developer whitelist management: ``/whitelist add|remove|start|end|list``.

Whitelist mode starts **off**; while off, everyone can use devBot. Once
``/whitelist start`` is run, the global gate in :class:`devbot.bot.DevTree`
blocks every command except for whitelisted users and ``DEV_ID``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...checks import developer_only
from ...constants import Color, Emojis
from ...errors import AlreadyWhitelistedError, BotError, NotWhitelistedError
from ...ui import success, themed

if TYPE_CHECKING:
    from ...bot import DevBot


class WhitelistCog(commands.Cog, name="admin-whitelist"):
    whitelist = app_commands.Group(name="whitelist", description="Manage who can use devBot (developer only).")

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    async def _mode_label(self) -> str:
        return "🔒 **ON** — only whitelisted users can use commands" if await self.bot.db.whitelist_mode_enabled() else "🌍 **OFF** — everyone can use commands"

    # ------------------------------------------------------------------ /whitelist add <user>
    @whitelist.command(name="add", description="Allow a Discord user to use devBot while the whitelist is active.")
    @app_commands.describe(user="The Discord user to whitelist.")
    @developer_only()
    async def add(self, interaction: discord.Interaction, user: discord.User) -> None:
        if user.bot:
            raise BotError("Bots can't be whitelisted.", title="Invalid User")
        added = await self.bot.db.whitelist_add(user.id, interaction.user.id)
        if not added:
            raise AlreadyWhitelistedError(f"{user.mention} (`{user.id}`) is already on the whitelist.")
        embed = success(
            self.bot,
            f"{Emojis.CHECK} User Whitelisted",
            f"{user.mention} (`{user.id}`) can now use devBot.\nWhitelist mode is {await self._mode_label()}.",
        )
        embed.set_author(name=str(user), icon_url=user.display_avatar.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /whitelist remove <user>
    @whitelist.command(name="remove", description="Remove a Discord user from the whitelist.")
    @app_commands.describe(user="The Discord user to remove.")
    @developer_only()
    async def remove(self, interaction: discord.Interaction, user: discord.User) -> None:
        removed = await self.bot.db.whitelist_remove(user.id)
        if not removed:
            raise NotWhitelistedError(f"{user.mention} (`{user.id}`) isn't on the whitelist.")
        embed = themed(
            self.bot,
            f"{Emojis.CROSS} User Removed",
            f"{user.mention} (`{user.id}`) can no longer use devBot while whitelist mode is on.\n"
            f"Whitelist mode is {await self._mode_label()}.",
            color=Color.ORANGE,
        )
        embed.set_author(name=str(user), icon_url=user.display_avatar.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /whitelist start
    @whitelist.command(name="start", description="Turn whitelist mode ON — only whitelisted users can use devBot.")
    @developer_only()
    async def start(self, interaction: discord.Interaction) -> None:
        was_enabled = await self.bot.db.whitelist_mode_enabled()
        await self.bot.db.set_whitelist_mode(True)
        count = len(await self.bot.db.whitelist_list())
        embed = themed(
            self.bot,
            f"🔒 Whitelist Mode {'Already On' if was_enabled else 'Enabled'}",
            f"Only whitelisted users and the developer can use devBot commands now.\n"
            f"**{count}** user(s) are currently whitelisted.",
            color=Color.ORANGE,
        )
        embed.set_footer(text="Manage access with /whitelist add and /whitelist remove")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /whitelist end
    @whitelist.command(name="end", description="Turn whitelist mode OFF — everyone can use devBot again.")
    @developer_only()
    async def end(self, interaction: discord.Interaction) -> None:
        was_enabled = await self.bot.db.whitelist_mode_enabled()
        await self.bot.db.set_whitelist_mode(False)
        embed = success(
            self.bot,
            f"🌍 Whitelist Mode {'Disabled' if was_enabled else 'Already Off'}",
            "Everyone can use devBot commands again. Your whitelist entries were kept for next time.",
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /whitelist list
    @whitelist.command(name="list", description="Show whitelist mode, the whitelisted users and the developer.")
    @developer_only()
    async def list_users(self, interaction: discord.Interaction) -> None:
        entries = await self.bot.db.whitelist_list()
        enabled = await self.bot.db.whitelist_mode_enabled()
        embed = themed(
            self.bot,
            "Whitelist Overview",
            f"Whitelist mode: {await self._mode_label()}\nDeveloper bypass: <@{self.bot.settings.dev_id}>",
        )
        if entries:
            lines = [f"• <@{user_id}> (`{user_id}`)" for user_id in entries[:40]]
            if len(entries) > 40:
                lines.append(f"…and **{len(entries) - 40}** more")
            embed.add_field(name=f"Whitelisted users ({len(entries)})", value="\n".join(lines)[:1024], inline=False)
        else:
            embed.add_field(name="Whitelisted users (0)", value="Nobody is whitelisted yet.", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(WhitelistCog(bot))

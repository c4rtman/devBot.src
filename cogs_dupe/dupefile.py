"""``/dupefile`` — build today's updated world info file from Epic's world endpoint.

Fetches ``/fortnite/api/game/v2/world/info`` and recursively rewrites every
outpost zone-theme node:

    zoneTheme == "/STW_Zones/World/ZoneThemes/Outposts/BP_ZT_TheOutpost_PvE_01.BP_ZT_TheOutpost_PvE_01_C"
    tileType  == "Outpost"  ->  "AlwaysActive"

The rewritten document is attached as ``dupe-DD-MM-YY.json`` (US Eastern date).
"""

from __future__ import annotations

import io
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
from discord.ext import commands

from ..constants import Emojis
from ..ui import themed

if TYPE_CHECKING:
    from ..bot import DevBot

log = logging.getLogger(__name__)

TARGET_ZONE_THEME = (
    "/STW_Zones/World/ZoneThemes/Outposts/BP_ZT_TheOutpost_PvE_01.BP_ZT_TheOutpost_PvE_01_C"
)


def _eastern_now() -> datetime:
    try:
        return datetime.now(ZoneInfo("America/New_York"))
    except ZoneInfoNotFoundError:  # Windows without tzdata: US Eastern is UTC-5 in winter / UTC-4 in summer
        now = datetime.now(timezone.utc)
        offset = -4 if 3 <= now.month <= 11 else -5
        return now.astimezone(timezone(timedelta(hours=offset)))


def current_file_stamp() -> str:
    """Return the US-Eastern date stamp ``DD-MM-YY`` used in the attachment name."""
    now = _eastern_now()
    return f"{now.day:02d}-{now.month:02d}-{now.year % 100:02d}"


def rewrite_outposts(node: Any) -> int:
    """Recursively rewrite matching outpost nodes **in place**. Returns how many changed."""
    changed = 0
    if isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                changed += rewrite_outposts(item)
    elif isinstance(node, dict):
        for value in node.values():
            if isinstance(value, (dict, list)):
                changed += rewrite_outposts(value)
        if node.get("zoneTheme") == TARGET_ZONE_THEME and node.get("tileType") == "Outpost":
            node["tileType"] = "AlwaysActive"
            changed += 1
    return changed


class DupeFileCog(commands.Cog, name="cogs_dupe_file"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    @app_commands.command(name="dupefile", description="Generate today's updated dupe world file (dupe-DD-MM-YY.json).")
    async def dupefile(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        avatar = await self.bot.accounts.avatar_url(bearer)
        world = await self.bot.epic.get_world_info(bearer.access_token, "en")
        changed = rewrite_outposts(world)

        if not changed:
            embed = themed(
                self.bot,
                f"{Emojis.WARNING} No Updates Required",
                "The target outpost zone theme wasn't found with `tileType: \"Outpost\"` in today's world info — "
                "Epic may have already changed it or rotated the map.",
            )
            embed.set_author(name=bearer.display_name, icon_url=avatar)
            embed.set_footer(text="devBot Dupe Lab • world/info")
            await interaction.edit_original_response(embed=embed)
            return

        stamp = current_file_stamp()
        filename = f"dupe-{stamp}.json"
        payload = json.dumps(world, indent=4, ensure_ascii=False).encode("utf-8")
        file = discord.File(io.BytesIO(payload), filename=filename)

        embed = themed(
            self.bot,
            f"{Emojis.CHECK} Dupe File Generated",
            f"Recursively rewrote **{changed}** outpost node(s) from `Outpost` → `AlwaysActive`.\n"
            f"Your file is attached as **`{filename}`**.",
        )
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.add_field(name="Source", value="`fngw-mcp-gc-livefn.ol.epicgames.com/fortnite/api/game/v2/world/info`", inline=False)
        embed.add_field(name="Date stamp", value=f"`{stamp}` (US Eastern)", inline=True)
        embed.add_field(name="Nodes changed", value=f"`{changed}`", inline=True)
        embed.set_footer(text="devBot Dupe Lab • world/info")
        await interaction.edit_original_response(embed=embed, attachments=[file])


async def setup(bot: DevBot) -> None:
    await bot.add_cog(DupeFileCog(bot))

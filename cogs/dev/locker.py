"""Battle Royale locker browser: text listings and rendered PNG sheets."""

from __future__ import annotations

import io
import math
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import Emojis
from ...errors import BotError
from ...services.cosmetics import RARITY_COLORS
from ...services.locker import PER_PAGE, TYPE_LABELS
from ...ui import themed

if TYPE_CHECKING:
    from ...bot import DevBot

TYPE_CHOICES = [
    app_commands.Choice(name="All Cosmetics", value="all"),
    app_commands.Choice(name="Outfits", value="outfit"),
    app_commands.Choice(name="Back Bling", value="backpack"),
    app_commands.Choice(name="Harvesting Tools", value="pickaxe"),
    app_commands.Choice(name="Emotes", value="emote"),
    app_commands.Choice(name="Gliders", value="glider"),
    app_commands.Choice(name="Contrails", value="contrail"),
    app_commands.Choice(name="Wraps", value="wrap"),
    app_commands.Choice(name="Loading Screens", value="loadingscreen"),
    app_commands.Choice(name="Music Packs", value="music"),
]

RARITY_CHOICES = [
    app_commands.Choice(name="Common", value="common"),
    app_commands.Choice(name="Uncommon", value="uncommon"),
    app_commands.Choice(name="Rare", value="rare"),
    app_commands.Choice(name="Epic", value="epic"),
    app_commands.Choice(name="Legendary", value="legendary"),
    app_commands.Choice(name="Mythic", value="mythic"),
    app_commands.Choice(name="Exotic", value="exotic"),
    app_commands.Choice(name="Icon", value="icon"),
    app_commands.Choice(name="Marvel", value="marvel"),
    app_commands.Choice(name="DC", value="dc"),
    app_commands.Choice(name="Star Wars", value="starwars"),
    app_commands.Choice(name="Gaming Legends", value="gaminglegends"),
    app_commands.Choice(name="Shadow", value="shadow"),
    app_commands.Choice(name="Slurp", value="slurp"),
    app_commands.Choice(name="Frozen", value="frozen"),
    app_commands.Choice(name="Lava", value="lava"),
    app_commands.Choice(name="Dark", value="dark"),
]

TEXT_PER_PAGE = 18


class LockerCog(commands.Cog, name="dev-locker"):
    locker = app_commands.Group(name="locker", description="Browse your Battle Royale locker.")

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    async def _load(
        self,
        interaction: discord.Interaction,
        kind: app_commands.Choice[str] | None,
        rarity: app_commands.Choice[str] | None,
        search: str | None,
        favourites_only: bool,
    ):
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        owned = await self.bot.locker.fetch(bearer)
        type_key = kind.value if kind else "all"
        filtered = self.bot.locker.filter(
            owned,
            type_key=type_key,
            rarity=rarity.value if rarity else None,
            search=search,
            favourites_only=favourites_only,
        )
        return bearer, owned, filtered, type_key

    @staticmethod
    def _describe(type_key: str, rarity: str | None, search: str | None, favourites_only: bool) -> str:
        parts = [TYPE_LABELS.get(type_key, "All cosmetics")] if type_key != "all" else ["All cosmetics"]
        if rarity:
            parts.append(rarity.title())
        if favourites_only:
            parts.append("Favourites ★")
        if search:
            parts.append(f"search “{search}”")
        return " • ".join(parts)

    @locker.command(name="text", description="List your Battle Royale locker as a clean text embed.")
    @app_commands.describe(
        kind="Filter by cosmetic type.",
        rarity="Filter by rarity.",
        search="Search by name or cosmetic ID.",
        favourites_only="Only show favourited cosmetics.",
        page="Page number.",
    )
    @app_commands.choices(kind=TYPE_CHOICES, rarity=RARITY_CHOICES)
    async def locker_text(
        self,
        interaction: discord.Interaction,
        kind: app_commands.Choice[str] | None = None,
        rarity: app_commands.Choice[str] | None = None,
        search: str | None = None,
        favourites_only: bool = False,
        page: app_commands.Range[int, 1, 500] = 1,
    ) -> None:
        await interaction.response.defer(thinking=True)
        bearer, owned, filtered, type_key = await self._load(interaction, kind, rarity, search, favourites_only)
        pages = max(1, math.ceil(len(filtered) / TEXT_PER_PAGE))
        if not filtered:
            raise BotError("No cosmetics match those filters.", title="Empty Locker Filter")
        if page > pages:
            raise BotError(f"Page **{page}** doesn't exist — there are only **{pages}** page(s).", title="Page Out Of Range")

        start = (page - 1) * TEXT_PER_PAGE
        chunk = filtered[start : start + TEXT_PER_PAGE]
        lines: list[str] = []
        for index, cosmetic in enumerate(chunk, start=start + 1):
            star = " ★" if cosmetic.favourite else ""
            lines.append(
                f"`{index:>3}.` **{discord.utils.escape_markdown(cosmetic.name)}**{star}\n"
                f"{Emojis.REPLY} {cosmetic.type_label} • {cosmetic.rarity.title()}"
            )
        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(
            self.bot,
            f"{bearer.display_name}'s Locker",
            f"**{len(filtered)}** of **{len(owned)}** owned cosmetics — {self._describe(type_key, rarity.value if rarity else None, search, favourites_only)}",
        )
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.set_thumbnail(url=avatar)
        embed.description = (embed.description or "") + "\n\n" + "\n".join(lines)
        embed.set_footer(text=f"Page {page}/{pages} • devBot Locker")
        await interaction.edit_original_response(embed=embed)

    @locker.command(name="image", description="Render your Battle Royale locker as a 4×4 cosmetic art sheet.")
    @app_commands.describe(
        kind="Filter by cosmetic type.",
        rarity="Filter by rarity.",
        search="Search by name or cosmetic ID.",
        favourites_only="Only show favourited cosmetics.",
        page="Sheet number (16 cosmetics per sheet).",
    )
    @app_commands.choices(kind=TYPE_CHOICES, rarity=RARITY_CHOICES)
    async def locker_image(
        self,
        interaction: discord.Interaction,
        kind: app_commands.Choice[str] | None = None,
        rarity: app_commands.Choice[str] | None = None,
        search: str | None = None,
        favourites_only: bool = False,
        page: app_commands.Range[int, 1, 100] = 1,
    ) -> None:
        await interaction.response.defer(thinking=True)
        bearer, owned, filtered, type_key = await self._load(interaction, kind, rarity, search, favourites_only)
        pages = max(1, math.ceil(len(filtered) / PER_PAGE))
        if not filtered:
            raise BotError("No cosmetics match those filters.", title="Empty Locker Filter")
        if page > pages:
            raise BotError(f"Sheet **{page}** doesn't exist — there are only **{pages}** sheet(s).", title="Page Out Of Range")

        start = (page - 1) * PER_PAGE
        chunk = filtered[start : start + PER_PAGE]
        subtitle = f"{self._describe(type_key, rarity.value if rarity else None, search, favourites_only)} • {len(filtered)} matches • sheet {page}/{pages}"
        png = await self.bot.locker.render_page(chunk, title=f"{bearer.display_name}'s Locker", subtitle=subtitle)
        file = discord.File(io.BytesIO(png), filename="locker.png")
        embed = themed(
            self.bot,
            f"{bearer.display_name}'s Locker",
            f"**{len(filtered)}** of **{len(owned)}** owned cosmetics — {self._describe(type_key, rarity.value if rarity else None, search, favourites_only)}",
        )
        embed.set_image(url="attachment://locker.png")
        embed.set_footer(text=f"Sheet {page}/{pages} • devBot Locker")
        await interaction.edit_original_response(embed=embed, attachments=[file])


async def setup(bot: DevBot) -> None:
    await bot.add_cog(LockerCog(bot))

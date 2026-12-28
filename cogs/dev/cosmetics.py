"""Cosmetic lookup, archiving, playlist info and favourites."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import Color, Emojis
from ...epic import EpicGamesAPIError, first_profile, iter_items
from ...errors import BotError
from ...ui import success, themed

if TYPE_CHECKING:
    from ...bot import DevBot


class CosmeticsCog(commands.Cog, name="dev-cosmetics"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------ /archive
    @app_commands.command(name="archive", description="Archive or unarchive a Battle Royale cosmetic you own.")
    @app_commands.describe(name="Cosmetic name.", change="Archive or unarchive it.")
    @app_commands.choices(
        change=[
            app_commands.Choice(name="Archive", value="Archived"),
            app_commands.Choice(name="Unarchive", value="Unarchived"),
        ]
    )
    async def archive(self, interaction: discord.Interaction, name: str, change: app_commands.Choice[str]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        cosmetic = await self.bot.cosmetics.search_cosmetic(name)
        response = await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "athena", "QueryProfile")
        profile = first_profile(response)
        item_id = next(
            (
                found_id
                for found_id, item in iter_items(profile)
                if cosmetic.id.lower() in str(item.get("templateId") or "").lower()
            ),
            None,
        )
        if item_id is None:
            raise BotError(
                f"You don't own **{cosmetic.name}** on **{bearer.display_name}**.",
                title="Cosmetic Not Owned",
            )
        archived = change.value == "Archived"
        await self.bot.epic.compose_mcp(
            bearer.access_token,
            bearer.account_id,
            "athena",
            "SetItemArchivedStatusBatch",
            {"itemIds": [item_id], "archived": archived},
        )
        verb = "Archived" if archived else "Unarchived"
        embed = success(self.bot, f"{Emojis.CHECK} {verb}", f"**{cosmetic.name}** is now {change.value.lower()}.")
        embed.set_author(name=cosmetic.name, icon_url=cosmetic.icon)
        embed.set_thumbnail(url=cosmetic.icon)
        embed.color = cosmetic.rarity_color if archived else Color.GREEN
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /favorite
    @app_commands.command(name="favorite", description="Add a playlist or island code to your Epic favourites.")
    @app_commands.describe(playlist="Playlist or island code, e.g. playlist_defaultsolo.")
    async def favorite(self, interaction: discord.Interaction, playlist: str) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        playlist_id = playlist.strip().lower()
        try:
            await self.bot.epic.send_favorite(bearer.access_token, bearer.account_id, playlist_id)
        except EpicGamesAPIError as exc:
            if exc.code and exc.code.endswith("discovery.invalid_link_code"):
                raise BotError(
                    f"`{playlist_id}` is not a valid playlist ID or island code.", title="Invalid Playlist"
                ) from exc
            raise
        embed = success(self.bot, f"{Emojis.CHECK} Added to Favourites", f"**{playlist_id}** is now in your favourites.")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /playlist-info
    @app_commands.command(name="playlist-info", description="Look up a Battle Royale playlist's details.")
    @app_commands.describe(name="Playlist name to search for.")
    async def playlist_info(self, interaction: discord.Interaction, name: str) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        playlist = await self.bot.cosmetics.find_playlist(name)
        disabled = False
        try:
            meta = await self.bot.epic.get_mnemonic_meta(bearer.access_token, playlist.id.lower())
            disabled = bool(meta.get("disabled"))
        except EpicGamesAPIError as exc:
            if exc.code and exc.code.endswith("links.link_disabled"):
                disabled = True

        embed = themed(self.bot, playlist.name, playlist.description or "No description provided.")
        embed.set_author(name=playlist.name)
        if playlist.showcase:
            embed.set_image(url=playlist.showcase)
        embed.add_field(name="Playlist ID", value=f"`{playlist.id}`", inline=False)
        if playlist.sub_name:
            embed.add_field(name="Team Mode", value=playlist.sub_name, inline=True)
        embed.add_field(
            name="Status",
            value=f"{Emojis.CROSS} Disabled" if disabled else f"{Emojis.CHECK} Available",
            inline=True,
        )
        embed.set_footer(text=f"Playlist ID: {playlist.id}")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /search
    @app_commands.command(name="search", description="Look up a Battle Royale cosmetic on Fortnite-API.")
    @app_commands.describe(name="Cosmetic name.", kind="Optional cosmetic type filter.")
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="Outfit", value="outfit"),
            app_commands.Choice(name="Back Bling", value="backpack"),
            app_commands.Choice(name="Pickaxe", value="pickaxe"),
            app_commands.Choice(name="Emote", value="emote"),
            app_commands.Choice(name="Glider", value="glider"),
            app_commands.Choice(name="Contrail", value="contrail"),
            app_commands.Choice(name="Wrap", value="wrap"),
            app_commands.Choice(name="Loading Screen", value="loadingscreen"),
            app_commands.Choice(name="Music Pack", value="music"),
        ]
    )
    async def search(self, interaction: discord.Interaction, name: str, kind: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        cosmetic = await self.bot.cosmetics.search_cosmetic(name, kind=kind.value if kind else None)
        embed = themed(self.bot, cosmetic.name, cosmetic.description or None, color=cosmetic.rarity_color)
        embed.set_author(name=cosmetic.name)
        embed.set_thumbnail(url=cosmetic.icon)
        embed.add_field(name="Type", value=f"`{cosmetic.type.title()}`", inline=True)
        embed.add_field(name="Rarity", value=f"`{cosmetic.rarity.title()}`", inline=True)
        if cosmetic.series:
            embed.add_field(name="Series", value=f"`{cosmetic.series}`", inline=True)
        if cosmetic.introduction:
            embed.add_field(name="Introduced", value=cosmetic.introduction[:1024], inline=False)
        embed.add_field(name="Cosmetic ID", value=f"`{cosmetic.id}`", inline=False)
        embed.set_image(url=cosmetic.icon)
        await interaction.edit_original_response(embed=embed)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(CosmeticsCog(bot))

"""Build or remodel the **devBot Support** server layout (categories, channels, icon)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import discord

from ..constants import Assets, Emojis

if TYPE_CHECKING:
    from ..bot import DevBot

log = logging.getLogger(__name__)

SUPPORT_SERVER_NAME = "devBot Support"


@dataclass(slots=True)
class ChannelSpec:
    name: str
    topic: str
    slowmode: int = 0


CATEGORY_LAYOUT: dict[str, list[ChannelSpec]] = {
    "📌 Information": [
        ChannelSpec("welcome", "Start here — what devBot is and how to link your Epic account."),
        ChannelSpec("rules", "Support server and devBot usage rules."),
        ChannelSpec("announcements", "devBot updates, maintenance and new features."),
    ],
    "🤖 devBot": [
        ChannelSpec("commands", "Full devBot command list and tips."),
        ChannelSpec("support", "Ask for help with devBot."),
        ChannelSpec("status", "Service status and Epic endpoint outages."),
    ],
    "💬 Community": [
        ChannelSpec("general", "Chat about Fortnite and Save the World.", slowmode=5),
        ChannelSpec("off-topic", "Anything that isn't Fortnite."),
        ChannelSpec("media", "Clips, screenshots and locker renders."),
    ],
    "🛠️ Staff": [
        ChannelSpec("mod-log", "Staff moderation log."),
        ChannelSpec("bot-audit", "devBot login and maintenance logs."),
    ],
}


@dataclass(slots=True)
class RemodelSummary:
    name_updated: bool = False
    icon_updated: bool = False
    categories_added: list[str] = field(default_factory=list)
    channels_added: list[str] = field(default_factory=list)
    existing: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name_updated": self.name_updated,
            "icon_updated": self.icon_updated,
            "categories_added": self.categories_added,
            "channels_added": self.channels_added,
            "existing": self.existing,
            "errors": self.errors,
        }


class SupportServerService:
    """Applies the devBot Support template to a guild.

    Discord's API does not let bots create guilds, so this runs when devBot is
    invited to a server (``on_guild_join``) and from ``/dev setup``. The server
    should be created by a human and devBot invited with Manage Server.
    """

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    @staticmethod
    def invite_url(client_id: int, guild_id: int | None = None) -> str:
        url = (
            f"https://discord.com/oauth2/authorize?client_id={client_id}"
            "&permissions=8&scope=bot%20applications.commands"
        )
        if guild_id:
            url += f"&guild_id={guild_id}"
        return url

    async def remodel(self, guild: discord.Guild) -> RemodelSummary:
        summary = RemodelSummary()
        me = guild.me

        # Server identity: name + icon taken from the bot PFP.
        edit_kwargs: dict[str, Any] = {}
        if guild.name != SUPPORT_SERVER_NAME:
            edit_kwargs["name"] = SUPPORT_SERVER_NAME
        if Assets.PFP.exists():
            edit_kwargs["icon"] = Assets.PFP.read_bytes()
        if edit_kwargs:
            try:
                await guild.edit(**edit_kwargs, reason="devBot support server setup")
                summary.name_updated = "name" in edit_kwargs
                summary.icon_updated = "icon" in edit_kwargs
            except discord.Forbidden:
                summary.errors.append("Missing Manage Server permission to update the server name/icon.")
            except discord.HTTPException as exc:
                summary.errors.append(f"Server edit failed: {exc}")

        categories = {category.name.strip().lower(): category for category in guild.categories}
        existing_channels = {channel.name.strip().lower(): channel for channel in guild.channels}

        for category_name, specs in CATEGORY_LAYOUT.items():
            category = categories.get(category_name.strip().lower())
            if category is None:
                try:
                    category = await guild.create_category(category_name, reason="devBot support server layout")
                    categories[category_name.strip().lower()] = category
                    summary.categories_added.append(category_name)
                except discord.HTTPException as exc:
                    summary.errors.append(f"Could not create category {category_name}: {exc}")
                    continue

            for spec in specs:
                channel = existing_channels.get(spec.name.strip().lower())
                if channel is None:
                    try:
                        channel = await guild.create_text_channel(
                            spec.name,
                            category=category,
                            topic=spec.topic,
                            slowmode_delay=spec.slowmode,
                            reason="devBot support server layout",
                        )
                        existing_channels[spec.name.strip().lower()] = channel
                        summary.channels_added.append(f"#{spec.name}")
                        await self._seed_channel(channel, spec)
                    except discord.HTTPException as exc:
                        summary.errors.append(f"Could not create #{spec.name}: {exc}")
                else:
                    summary.existing += 1
                    current_category = getattr(channel, "category", None)
                    if current_category is None or current_category.id != category.id:
                        try:
                            await channel.edit(category=category, reason="devBot support server layout")
                        except discord.HTTPException:
                            pass

        return summary

    async def _seed_channel(self, channel: discord.TextChannel, spec: ChannelSpec) -> None:
        """Post one starter message into newly created informational channels."""
        if spec.name not in {"welcome", "rules", "commands"}:
            return
        try:
            if spec.name == "welcome":
                embed = discord.Embed(
                    title=f"Welcome to {SUPPORT_SERVER_NAME} {Emojis.INFO}",
                    description=(
                        "devBot is a modern Python port of the Koex Fortnite utility suite with a built-in "
                        "Save the World toolbox, locker renderer and Dupe Lab.\n\n"
                        "**Get started**\n"
                        f"{Emojis.REPLY} Run `/login` in any channel where devBot can see you\n"
                        f"{Emojis.REPLY} Read `#commands` for every command\n"
                        f"{Emojis.REPLY} Ask in `#support` if something doesn't work"
                    ),
                    color=self.bot.theme_color,
                )
                embed.set_footer(text="devBot Support • configured automatically")
                await channel.send(embed=embed)
            elif spec.name == "rules":
                embed = discord.Embed(
                    title="Server Rules",
                    description=(
                        "1. Be respectful — no harassment, hate speech or slurs.\n"
                        "2. Never share Epic authorization codes, device secrets or account access.\n"
                        "3. No scams, account selling or impersonation.\n"
                        "4. Keep support questions in `#support`.\n"
                        "5. devBot's Dupe Lab is a legacy utility — do not advertise paid duping services."
                    ),
                    color=self.bot.theme_color,
                )
                await channel.send(embed=embed)
            elif spec.name == "commands":
                embed = discord.Embed(
                    title="devBot Command Cheat Sheet",
                    description=(
                        "**Account** — `/login` `/logout` `/switch-accounts` `/account-page` `/who` `/ping`\n"
                        "**Profile** — `/profile stw` `/stw overview` `/stw resources` `/stw claim-daily` "
                        "`/accolades` `/vbucks` `/who`\n"
                        "**Research** — `/research collect` `/research status` `/research upgrade` `/autoresearch enable|disable|status`\n"
                        "**Locker** — `/locker text` `/locker image` `/search` `/archive` `/ghostequip` `/fakelevel` `/fakecrownwins`\n"
                        "**Friends & party** — `/friend` `/unfriend` `/manage-friends` `/leave` `/favorite` `/playlist-info`\n"
                        "**Dupe Lab** — `/dupe` `/dupe-legacy` `/dupefile`\n"
                        "**Utility** — `/pfp` `/composemcp` `/anticheat` `/help`\n"
                        "**Developer** — `/dev setup` `/dev upload-emojis` `/dev sync` `/dev theme` `/whitelist add|remove|start|end|list`"
                    ),
                    color=self.bot.theme_color,
                )
                await channel.send(embed=embed)
        except discord.HTTPException:
            log.debug("Could not seed #%s", spec.name, exc_info=True)

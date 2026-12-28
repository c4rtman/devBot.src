"""Save the World: profile overview, resources, daily rewards, research and accolades."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import (
    ACHIEVEMENT_ICONS,
    BANNER_ICON_URL,
    Color,
    Emojis,
    OUTPOST_NAMES,
    RESEARCH_ICONS,
    RESOURCE_NAMES,
)
from ...epic import (
    EpicGamesAPIError,
    first_profile,
    format_utc,
    item_attributes,
    iter_items,
    parse_utc,
    seconds_from_now,
    stats_attributes,
)
from ...errors import BotError
from ...services.research import MAX_RESEARCH_LEVEL, STAT_LABELS, STATS, research_cost
from ...ui import success, themed

if TYPE_CHECKING:
    from ...bot import DevBot


def _profile_name(bearer_display: str) -> str:
    return discord.utils.escape_markdown(bearer_display)


async def _fetch_banner(bot: DevBot, bearer) -> str | None:
    try:
        response = await bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "athena", "QueryProfile")
        profile = first_profile(response)
        for _, item in iter_items(profile):
            if str(item.get("templateId") or "").startswith("CosmeticLocker:"):
                banner_id = item_attributes(item).get("banner_icon_template")
                if banner_id:
                    return BANNER_ICON_URL.format(banner_id=banner_id)
    except Exception:
        return None
    return None


class SaveTheWorldCog(commands.Cog, name="dev-stw"):
    stw = app_commands.Group(name="stw", description="Save the World overview and resources.")
    research = app_commands.Group(name="research", description="Collect and spend Save the World research points.")
    autoresearch = app_commands.Group(name="autoresearch", description="Automatic research collection and upgrades.")
    profile_group = app_commands.Group(name="profile", description="View your Fortnite profiles.")

    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------ shared builders
    async def _overview_embed(self, interaction: discord.Interaction, bearer) -> discord.Embed:
        campaign = first_profile(
            await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "campaign", "QueryPublicProfile")
        )
        attrs = stats_attributes(campaign)
        level = attrs.get("level", 0)
        maxed = bool(attrs.get("rewards_claimed_post_max_level"))
        research_levels = attrs.get("research_levels") if isinstance(attrs.get("research_levels"), dict) else {}

        achievements: list[str] = []
        for _, item in iter_items(campaign):
            template = str(item.get("templateId") or "")
            if template in ACHIEVEMENT_ICONS and item_attributes(item).get("quest_state") == "Claimed":
                achievements.append(ACHIEVEMENT_ICONS[template])

        outposts: list[str] = []
        try:
            metadata = first_profile(
                await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "metadata", "QueryProfile")
            )
            entries: list[tuple[str, dict[str, Any]]] = []
            for _, item in iter_items(metadata):
                template = str(item.get("templateId") or "")
                if template in OUTPOST_NAMES:
                    entries.append((template, item_attributes(item)))
            entries.sort(key=lambda entry: entry[0])
            for template, item_attrs in entries:
                info = item_attrs.get("outpost_core_info") if isinstance(item_attrs.get("outpost_core_info"), dict) else {}
                wave = info.get("highestEnduranceWaveReached", 0)
                outposts.append(
                    f"**{OUTPOST_NAMES[template]}** — Level `{item_attrs.get('level', 0)}/10`\n"
                    f"{Emojis.REPLY} Endurance wave `{wave}/30`"
                )
        except Exception:
            outposts.append("Storm Shield data is unavailable right now.")

        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(
            self.bot,
            f"{_profile_name(bearer.display_name)}'s Save the World Profile",
            "A snapshot of your commander progression.",
        )
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.set_thumbnail(url=avatar)
        embed.add_field(
            name="Commander Level",
            value=f"**{level:,}**" + (" `MAX`" if maxed else ""),
            inline=True,
        )
        research_text = "  ".join(
            f"{RESEARCH_ICONS.get(stat, '•')} `{int(research_levels.get(stat) or 0)}`" for stat in STATS
        )
        embed.add_field(name="Research", value=research_text or "No research data.", inline=False)
        embed.add_field(name="Storm Shields", value="\n".join(outposts)[:1024] or "No homebase data.", inline=False)
        embed.add_field(
            name="Achievements",
            value=" ".join(achievements) if achievements else "Nothing claimed yet.",
            inline=False,
        )
        embed.set_footer(text=f"Account {bearer.account_id} • devBot Save the World")
        return embed

    # ------------------------------------------------------------------ /profile stw
    @profile_group.command(name="stw", description="View your Save the World profile.")
    async def profile_stw(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        embed = await self._overview_embed(interaction, bearer)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /stw overview
    @stw.command(name="overview", description="Save the World overview: level, Storm Shields, research and achievements.")
    async def stw_overview(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        embed = await self._overview_embed(interaction, bearer)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /stw resources
    @stw.command(name="resources", description="Show your Save the World crafting resources and currencies.")
    async def stw_resources(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        profile = first_profile(
            await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "campaign", "QueryProfile")
        )
        totals: dict[str, float] = {}
        for _, item in iter_items(profile):
            template = str(item.get("templateId") or "")
            if not template.startswith("AccountResource:"):
                continue
            name = RESOURCE_NAMES.get(template) or template.split(":", 1)[-1].replace("_", " ").title()
            totals[name] = totals.get(name, 0.0) + float(item.get("quantity") or 0)
        ordered = sorted(totals.items(), key=lambda entry: (-entry[1], entry[0]))
        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(
            self.bot,
            f"{_profile_name(bearer.display_name)}'s Resources",
            f"Tracking **{len(ordered)}** resource stacks from your campaign profile.",
        )
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.set_thumbnail(url=avatar)
        if ordered:
            lines = [f"**{value:,.0f}** — {name}" for name, value in ordered]
            embed.add_field(name="Inventory", value="\n".join(lines)[:1024], inline=False)
        else:
            embed.add_field(name="Inventory", value="No resources found on this account.", inline=False)
        embed.set_footer(text=f"Account {bearer.account_id} • devBot resources")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /stw claim-daily
    @stw.command(name="claim-daily", description="Claim your Save the World daily login reward.")
    async def stw_claim_daily(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        response = await self.bot.epic.compose_mcp(
            bearer.access_token, bearer.account_id, "campaign", "ClaimLoginReward", {}
        )
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Daily Reward Checked",
            f"devBot asked Epic to claim today's login reward for **{_profile_name(bearer.display_name)}**.\n"
            "Open Save the World to see the updated reward track.",
        )
        notifications = response.get("notifications") if isinstance(response, dict) else None
        if isinstance(notifications, list) and notifications:
            embed.add_field(
                name="Epic Notifications",
                value="\n".join(str(n) for n in notifications[:5])[:1024],
                inline=False,
            )
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /research collect
    @research.command(name="collect", description="Claim all ready Save the World research collectors.")
    async def research_collect(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        points, claimed = await self.bot.research.collect_points(bearer)
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Research Collected",
            f"Claimed **{claimed}** collector(s) on **{_profile_name(bearer.display_name)}**.\n"
            f"Available research points: **{points:,}**.",
        )
        embed.set_author(name=bearer.display_name)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /research status
    @research.command(name="status", description="Show research levels, points and the cost of the next upgrade.")
    async def research_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        profile = await self.bot.research._campaign_profile(bearer)
        points = self.bot.research._points(profile)
        levels = self.bot.research._levels(profile)
        embed = themed(
            self.bot,
            f"Research Lab — {_profile_name(bearer.display_name)}",
            f"Available points: **{points:,}**",
        )
        for stat in STATS:
            level = levels[stat]
            next_cost = research_cost(level) if level < MAX_RESEARCH_LEVEL else None
            value = f"Level **{level}**"
            if next_cost is None:
                value += " • `MAX`"
            else:
                value += f" → next costs `{int(next_cost):,}`"
            embed.add_field(name=f"{RESEARCH_ICONS.get(stat, '•')} {STAT_LABELS[stat]}", value=value, inline=True)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /research upgrade
    @research.command(name="upgrade", description="Spend research points to upgrade one research stat.")
    @app_commands.choices(
        stat=[
            app_commands.Choice(name="Fortitude", value="fortitude"),
            app_commands.Choice(name="Offense", value="offense"),
            app_commands.Choice(name="Resistance", value="resistance"),
            app_commands.Choice(name="Technology", value="technology"),
        ]
    )
    async def research_upgrade(self, interaction: discord.Interaction, stat: app_commands.Choice[str]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        step = await self.bot.research.upgrade_stat(bearer, stat.value)
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Research Upgraded",
            f"{RESEARCH_ICONS.get(step.stat, '•')} **{step.label}** is now level **{step.level + 1}**.",
        )
        embed.add_field(name="Cost", value=f"`{int(step.cost):,}` points", inline=True)
        embed.add_field(name="Points before", value=f"`{step.points:,}`", inline=True)
        embed.add_field(name="Points after", value=f"`{max(0, step.points - int(step.cost)):,}`", inline=True)
        embed.set_author(name=bearer.display_name)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /autoresearch
    @autoresearch.command(name="enable", description="Enable the automatic research collector for your accounts.")
    async def autoresearch_enable(self, interaction: discord.Interaction) -> None:
        await self.bot.db.auto_research_set(interaction.user.id, True)
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Auto Research Enabled",
            f"devBot will collect research points and buy the cheapest upgrades every "
            f"**{self.bot.settings.auto_research_minutes} minutes**.",
        )
        if not self.bot.settings.auto_research_webhook_url:
            embed.add_field(
                name="Heads up",
                value="No `AUTO_RESEARCH_WEBHOOK_URL` is configured, so summaries will only be logged.",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @autoresearch.command(name="disable", description="Disable the automatic research collector.")
    async def autoresearch_disable(self, interaction: discord.Interaction) -> None:
        await self.bot.db.auto_research_set(interaction.user.id, False)
        embed = themed(self.bot, f"{Emojis.CROSS} Auto Research Disabled", "Your accounts will no longer be auto-researched.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @autoresearch.command(name="status", description="Check whether auto research is enabled for you.")
    async def autoresearch_status(self, interaction: discord.Interaction) -> None:
        enabled = await self.bot.db.auto_research_is_enabled(interaction.user.id)
        embed = themed(
            self.bot,
            "Auto Research Status",
            f"Status: {'🟢 Enabled' if enabled else '🔴 Disabled'}\n"
            f"Interval: every **{self.bot.settings.auto_research_minutes} minutes**\n"
            f"Next run: <t:{int(datetime.now(timezone.utc).timestamp()) + self.bot.settings.auto_research_minutes * 60}:R>",
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------------ /accolades
    @app_commands.command(name="accolades", description="Check your Save the World accolade XP and daily cap.")
    async def accolades(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        profile = first_profile(
            await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "campaign", "QueryProfile")
        )
        tracker = next(
            (item for _, item in iter_items(profile) if item.get("templateId") == "Token:stw_accolade_tracker"), None
        )
        if tracker is None:
            embed = themed(
                self.bot,
                "No Accolade Tracker Yet",
                "Epic hasn't created an accolade tracker for this account. Play a Save the World mission and try again.",
                color=Color.ORANGE,
            )
            await interaction.edit_original_response(embed=embed)
            return
        attrs = item_attributes(tracker)
        daily = int(attrs.get("daily_xp") or 0)
        last_update = parse_utc(attrs.get("last_update"))
        last_reset = parse_utc(attrs.get("last_reset"))
        now = datetime.now(timezone.utc)
        outdated = last_update is None or last_update.date() != now.date()
        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(
            self.bot,
            f"{_profile_name(bearer.display_name)}'s STW Accolades" + (" (Outdated)" if outdated else ""),
            "Daily accolade XP progress.",
        )
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.add_field(name="XP Earned Recently", value=f"⚡ **{daily:,}**", inline=True)
        embed.add_field(
            name="Daily Cap",
            value=f"{Emojis.CHECK} Reached" if daily >= 368_000 else f"`{368_000 - daily:,}` remaining",
            inline=True,
        )
        embed.add_field(name="Last Update", value=format_utc(last_update), inline=False)
        embed.add_field(name="Last Reset", value=format_utc(last_reset), inline=False)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /anticheat
    @app_commands.command(name="anticheat", description="Check which anti-cheat provider Epic assigns to your account.")
    async def anticheat(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        code = await self.bot.epic.create_exchange_code(bearer.access_token)
        caldera = await self.bot.epic.caldera_request(bearer.account_id, code)
        provider = caldera.get("provider") if isinstance(caldera, dict) else caldera
        embed = themed(
            self.bot,
            "Anti-Cheat Provider",
            f"Your current anti-cheat provider is **{provider or 'Unknown'}**.",
        )
        embed.set_author(name=bearer.display_name)
        await interaction.edit_original_response(embed=embed)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(SaveTheWorldCog(bot))

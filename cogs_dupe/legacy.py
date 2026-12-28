"""Dupe v2 — the legacy ``DestroyWorldItems`` Storm Shield flow, rebuilt as a guided panel.

The old Ri524ch-style flow:
  1. Join a friend's Storm Shield (their homebase) on the duping account.
  2. Drop the items you want to move onto the ground.
  3. Clear the world-state items with ``DestroyWorldItems`` so the outpost
     snapshot no longer holds them.
  4. Leave the homebase, rejoin, pick the dropped items back up, then leave
     again and check your backpack.

devBot only targets world-state entries (``WorldItem:``, ``World:``,
``Pickup:``, ``DroppedItem:``, ``Dropped:``, ``Homebase:`` templates) in the four
homebase profiles — it never touches weapons, traps or backpack items.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from ..constants import Color, Emojis
from ..epic import first_profile, iter_items
from ..errors import BotError, NotInHomebaseError
from ..ui import themed
from ..views import respond_with_error

if TYPE_CHECKING:
    from ..bot import DevBot

log = logging.getLogger(__name__)

HOMEBASE_PROFILES: tuple[str, ...] = ("outpost0", "theater0", "theater1", "theater2")
WORLD_ITEM_PREFIXES: tuple[str, ...] = (
    "WorldItem:",
    "World:",
    "Pickup:",
    "DroppedItem:",
    "Dropped:",
    "Homebase:",
)
MENU_SECONDS = 900

LEGACY_REASONS: tuple[str, ...] = (
    "**Not in the host's Storm Shield** — load into a friend's homebase, not your own.",
    "**Old panel** — panels expire after 15 minutes; open `/dupe-legacy` fresh.",
    "**Wrong account** — run `/who` and change accounts with `/switch-accounts` if needed.",
    "**Items weren't dropped first** — the world-state entries only exist after dropping items in the homebase.",
    "**Nothing to clear** — Scan must find world-state items before Clear is enabled.",
    "**Skipped the rejoin** — after Clear you must leave, rejoin the same homebase, pick items up and leave again.",
    "**Epic server-side validation** — Epic controls Save the World checks; this is a harmless legacy flow, never a guaranteed duplicate.",
)


async def _current_party(bot: DevBot, bearer) -> dict[str, Any]:
    data = await bot.epic.get_party(bearer.access_token, bearer.account_id)
    current = data.get("current") if isinstance(data, dict) else None
    if not current:
        raise NotInHomebaseError()
    return current[0]


def _world_item_ids(profile: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for item_id, item in iter_items(profile):
        template = str(item.get("templateId") or "")
        if template.startswith(WORLD_ITEM_PREFIXES):
            found.append(item_id)
    return found


class LegacyDupeView(discord.ui.View):
    def __init__(self, bot: DevBot, owner_id: int, account_id: str, display_name: str, avatar: str | None) -> None:
        super().__init__(timeout=MENU_SECONDS)
        self.bot = bot
        self.owner_id = owner_id
        self.account_id = account_id
        self.display_name = display_name
        self.avatar = avatar
        self.armed = False
        self.finished = False
        self.candidates: dict[str, list[str]] = {}
        self.message: discord.Message | None = None
        self.scan_button.disabled = True
        self.clear_button.disabled = True

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            embed = themed(
                self.bot,
                "Not your dupe panel",
                "Run `/dupe-legacy` yourself to open your own v2 panel.",
                color=Color.RED,
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return False
        return True

    def _embed(self, title: str, description: str, color: int | None = None) -> discord.Embed:
        embed = themed(self.bot, title, description, color=color)
        embed.set_author(name=self.display_name, icon_url=self.avatar)
        embed.set_footer(text=f"Dupe Lab v2 • {self.display_name} • legacy DestroyWorldItems flow")
        return embed

    async def _refresh_panel(self, interaction: discord.Interaction, *, closed: bool = False) -> None:
        if interaction.message is None:
            return
        if closed:
            embed = self._embed(
                "Legacy Dupe Session Closed",
                f"{Emojis.CROSS} Session finished. Run `/dupe-legacy` to open a new panel.",
                Color.GRAY,
            )
            try:
                await interaction.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass
            return
        try:
            await interaction.message.edit(view=self)
        except discord.HTTPException:
            pass

    async def on_timeout(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    # ------------------------------------------------------------------ Check Homebase
    @discord.ui.button(label="Check Homebase", style=discord.ButtonStyle.secondary, emoji="🏠", row=0)
    async def check_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=self._embed("Session finished", "Run `/dupe-legacy` to start again.", Color.ORANGE), ephemeral=True
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
            party = await _current_party(self.bot, bearer)
            members = party.get("members") if isinstance(party.get("members"), list) else []
            embed = self._embed(
                "Homebase Party Detected",
                f"{Emojis.CHECK} **{discord.utils.escape_markdown(self.display_name)}** is in a party. "
                "Make sure the party is hosted from a **friend's Storm Shield**.",
                Color.GREEN,
            )
            embed.add_field(name="Party ID", value=f"`{party.get('id', 'Unknown')}`", inline=False)
            embed.add_field(name="Party Members", value=f"`{len(members)}`", inline=True)
            embed.add_field(name="Your Account", value=f"`{bearer.account_id}`", inline=True)
            await interaction.edit_original_response(embed=embed)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

    # ------------------------------------------------------------------ Arm Session
    @discord.ui.button(label="Arm Session", style=discord.ButtonStyle.success, emoji="🔓", row=0)
    async def arm_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=self._embed("Session finished", "Run `/dupe-legacy` to start again.", Color.ORANGE), ephemeral=True
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
            await _current_party(self.bot, bearer)
            self.armed = True
            self.scan_button.disabled = False
            embed = self._embed(
                "Session Armed",
                f"{Emojis.CHECK} You're in a party. Now drop the item(s) you want to move on the "
                "Storm Shield floor, wait a few seconds, then press **Scan Homebase**.\n\n"
                f"{Emojis.WARNING} This legacy flow is a guided world-state cleanup. It cannot force Epic's "
                "server to duplicate anything.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
            await self._refresh_panel(interaction)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

    # ------------------------------------------------------------------ Scan Homebase
    @discord.ui.button(label="Scan Homebase", style=discord.ButtonStyle.primary, emoji="🔎", row=0)
    async def scan_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=self._embed("Session finished", "Run `/dupe-legacy` to start again.", Color.ORANGE), ephemeral=True
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            if not self.armed:
                raise BotError("Press **Arm Session** first so devBot knows you're in the homebase.", title="Not Armed")
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)

            async def scan(profile_id: str) -> tuple[str, list[str] | None, str | None]:
                try:
                    response = await self.bot.epic.compose_mcp(
                        bearer.access_token, bearer.account_id, profile_id, "QueryProfile"
                    )
                    return profile_id, _world_item_ids(first_profile(response)), None
                except Exception as exc:  # noqa: BLE001
                    return profile_id, None, str(exc)

            results = await asyncio.gather(*(scan(profile_id) for profile_id in HOMEBASE_PROFILES))
            self.candidates = {pid: ids for pid, ids, _ in results if ids}
            failed = [pid for pid, ids, _ in results if ids is None]
            total = sum(len(ids) for ids in self.candidates.values())
            self.clear_button.disabled = total == 0

            if total == 0:
                embed = self._embed(
                    "No World Items Found",
                    f"{Emojis.WARNING} devBot couldn't find any dropped world-state items in your homebase profiles.\n\n"
                    "• Drop the item(s) on the Storm Shield floor **first**\n"
                    "• Wait a few seconds for the world to save\n"
                    "• Press **Scan Homebase** again\n\n"
                    "No backpack weapons, traps or resources were touched.",
                    Color.ORANGE,
                )
                if failed:
                    embed.add_field(name="Profiles skipped", value=", ".join(f"`{p}`" for p in failed), inline=False)
            else:
                lines = [f"`{profile_id}` — **{len(ids)}** world item(s)" for profile_id, ids in self.candidates.items()]
                embed = self._embed(
                    "World Items Found",
                    f"{Emojis.CHECK} Found **{total}** dropped world-state item(s). "
                    "Press **Clear World Items** to run `DestroyWorldItems` on these entries only.",
                    Color.GREEN,
                )
                embed.add_field(name="Profiles", value="\n".join(lines)[:1024], inline=False)
                embed.add_field(
                    name="Safety",
                    value="Only `WorldItem:` / `World:` / `Pickup:` / `DroppedItem:` / `Dropped:` / `Homebase:` templates are included.",
                    inline=False,
                )
                if failed:
                    embed.add_field(name="Profiles skipped", value=", ".join(f"`{p}`" for p in failed), inline=False)
            await interaction.edit_original_response(embed=embed)
            await self._refresh_panel(interaction)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

    # ------------------------------------------------------------------ Clear World Items
    @discord.ui.button(label="Clear World Items", style=discord.ButtonStyle.danger, emoji="🧹", row=1)
    async def clear_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=self._embed("Session finished", "Run `/dupe-legacy` to start again.", Color.ORANGE), ephemeral=True
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            if not self.armed:
                raise BotError("Press **Arm Session** first.", title="Not Armed")
            if not self.candidates:
                raise BotError("Press **Scan Homebase** first so devBot can find the dropped world items.", title="Nothing To Clear")
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)

            cleared = 0
            for profile_id, item_ids in self.candidates.items():
                if not item_ids:
                    continue
                await self.bot.epic.compose_mcp(
                    bearer.access_token,
                    bearer.account_id,
                    profile_id,
                    "DestroyWorldItems",
                    {"itemIds": item_ids},
                )
                cleared += len(item_ids)

            self.clear_button.disabled = True
            self.arm_button.disabled = True
            self.scan_button.disabled = True
            embed = self._embed(
                "World Items Cleared",
                f"{Emojis.CHECK} Cleared **{cleared}** world-state item(s). Now finish the flow in Fortnite:\n\n"
                "**1.** Leave the homebase (or press **Leave Party** below and rejoin your friend)\n"
                "**2.** Rejoin the **same friend's Storm Shield**\n"
                "**3.** Pick the dropped item(s) back up from the ground\n"
                "**4.** Leave again and check your backpack\n\n"
                f"{Emojis.WARNING} If the items aren't there, Epic's validation rejected the legacy flow — "
                "that is expected on current patches.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
            await self._refresh_panel(interaction)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

    # ------------------------------------------------------------------ Leave Party
    @discord.ui.button(label="Leave Party", style=discord.ButtonStyle.secondary, emoji="🚪", row=1)
    async def leave_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=self._embed("Session finished", "Run `/dupe-legacy` to start again.", Color.ORANGE), ephemeral=True
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
            data = await self.bot.epic.get_party(bearer.access_token, bearer.account_id)
            current = data.get("current") if isinstance(data, dict) else None
            if current:
                await self.bot.epic.delete_party_member(bearer.access_token, bearer.account_id, current[0]["id"])
                description = (
                    f"{Emojis.CHECK} Left the party. Rejoin your friend's Storm Shield, pick up the dropped items, "
                    "then leave again to finish."
                )
            else:
                description = f"{Emojis.INFO} You weren't in a party, so there was nothing to leave."
            self.finished = True
            for child in self.children:
                if isinstance(child, discord.ui.Button):
                    child.disabled = True
            embed = self._embed("Party Left", description, Color.GREEN)
            await interaction.edit_original_response(embed=embed)
            await self._refresh_panel(interaction, closed=True)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


def build_legacy_embed(bot: DevBot, display_name: str, avatar: str | None) -> discord.Embed:
    embed = themed(
        bot,
        f"Dupe Lab v2 — {discord.utils.escape_markdown(display_name)}",
        "The rebuilt **legacy DestroyWorldItems flow**. devBot guides each step and only clears homebase "
        "**world-state** entries — never backpack gear.",
    )
    embed.set_author(name=display_name, icon_url=avatar)
    embed.set_thumbnail(url=avatar)
    embed.add_field(
        name="Step-by-step",
        value=(
            f"{Emojis.REPLY} **1.** Join a friend's Storm Shield and drop your item(s) on the ground.\n"
            f"{Emojis.REPLY} **2.** Press **Check Homebase**, then **Arm Session**.\n"
            f"{Emojis.REPLY} **3.** Wait a few seconds, press **Scan Homebase**, then **Clear World Items**.\n"
            f"{Emojis.REPLY} **4.** Leave and rejoin the same Storm Shield, pick the dropped items up, and leave again."
        ),
        inline=False,
    )
    embed.add_field(
        name=f"{Emojis.WARNING} Why this can fail",
        value="\n".join(f"• {reason}" for reason in LEGACY_REASONS)[:1024],
        inline=False,
    )
    embed.add_field(
        name="Panel buttons",
        value=(
            "`Check Homebase` verifies your party • `Arm Session` unlocks scanning • `Scan Homebase` previews "
            "world items • `Clear World Items` calls `DestroyWorldItems` • `Leave Party` resets the session."
        ),
        inline=False,
    )
    embed.set_footer(text=f"Dupe Lab v2 • {display_name} • panel expires after 15 minutes")
    return embed


async def send_legacy_panel(bot: DevBot, interaction: discord.Interaction) -> None:
    """Open the v2 panel. The caller must not have responded/deferred yet."""
    await interaction.response.defer(thinking=True, ephemeral=False)
    bearer = await bot.accounts.bearer(interaction.user.id)
    avatar = await bot.accounts.avatar_url(bearer)
    embed = build_legacy_embed(bot, bearer.display_name, avatar)
    view = LegacyDupeView(bot, interaction.user.id, bearer.account_id, bearer.display_name, avatar)
    message = await interaction.edit_original_response(embed=embed, view=view)
    view.message = message


class LegacyDupeCog(commands.Cog, name="cogs_dupe_legacy"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    @app_commands.command(name="dupe-legacy", description="Open the v2 Dupe Lab panel (legacy DestroyWorldItems flow).")
    async def dupe_legacy(self, interaction: discord.Interaction) -> None:
        await send_legacy_panel(self.bot, interaction)


async def setup(bot: DevBot) -> None:
    await bot.add_cog(LegacyDupeCog(bot))

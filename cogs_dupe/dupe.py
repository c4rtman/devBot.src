"""Dupe v1 — the updated Dupe Instructions panel (Timer · Start · Stop).

Flow:
  * Timer  — polls ``theater0`` ``profileLockExpiration`` and counts down the
             remaining profile write lock with a live progress bar.
  * Start  — confirms the account is in a friend's homebase, then calls
             ``ModifyQuickbar`` on ``theater0`` with three empty slots and an
             empty trap slot after the host has picked up the duper's items.
  * Stop   — leaves the party (which resets the session) and locks the panel.

No passwords are stored and no login is needed per session: devBot reuses the
account's saved device auth, so the two-hour device session note from the old
panels does not apply.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ..constants import Color, Emojis
from ..epic import first_profile, parse_utc
from ..errors import NotInHomebaseError
from ..ui import themed
from ..views import respond_with_error
from .legacy import send_legacy_panel

if TYPE_CHECKING:
    from ..bot import DevBot

log = logging.getLogger(__name__)

QUICKBAR_PAYLOAD = {"primaryQuickbarChoices": ["", "", ""], "secondaryQuickbarChoice": ""}
MENU_SECONDS = 900
POLL_SECONDS = 5

FAILURE_REASONS: tuple[str, ...] = (
    "**Old panel or stale build** — panels expire after 15 minutes and old versions used broken endpoints. Run `/dupe` fresh.",
    "**Wrong account selected** — run `/who`; if it's the wrong account, change it with `/switch-accounts`.",
    "**Not in a homebase** — you must be inside a **friend's Storm Shield**, not the lobby or your own base.",
    "**You are the party leader** — the friend hosting the Storm Shield has to own the party and stay online.",
    "**Host not on your friends list** — you and the homebase owner must be Epic friends.",
    "**Profile still locked** — wait for the Timer countdown to hit zero before pressing Start.",
    "**Incorrect drop/pickup order** — the duper drops items first, the host picks them up, then the host presses Start.",
    "**Full backpack or storage** — free up slots before picking items up, or the pickup fails silently.",
    "**Epic patched or throttled the endpoint** — Save the World dupes are server-side checks; if Epic changed them, nothing here can bypass that.",
    "**Login expired** — run `/login` again if devBot reports an expired Epic session.",
)

# Used by the panel footer and /help.
DUPE_DISCLAIMER = (
    "Updated Dupe Instructions: the host starts a friend's Storm Shield, invites the duper, "
    "picks up the dropped items, then presses Start in the `/dupe` panel. The duper joins, "
    "drops items, and waits to be kicked."
)


def progress_bar(ratio: float, width: int = 18) -> str:
    filled = max(0, min(width, int(round(ratio * width))))
    return "▰" * filled + "▱" * (width - filled)


class DupePanelView(discord.ui.View):
    """Timer / Start / Stop panel bound to one Discord user and one Epic account."""

    def __init__(self, bot: DevBot, owner_id: int, account_id: str, display_name: str, avatar: str | None) -> None:
        super().__init__(timeout=MENU_SECONDS)
        self.bot = bot
        self.owner_id = owner_id
        self.account_id = account_id
        self.display_name = display_name
        self.avatar = avatar
        self.finished = False
        self._timer_running = False
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            embed = themed(
                self.bot,
                "Not your dupe panel",
                "Run `/dupe` yourself to open your own Timer / Start / Stop panel.",
                color=Color.RED,
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    def _account_embed(self, title: str, description: str, color: int | None = None) -> discord.Embed:
        embed = themed(self.bot, title, description, color=color)
        embed.set_author(name=self.display_name, icon_url=self.avatar)
        embed.set_footer(text=f"Dupe Lab v1 • {self.display_name} • uses saved device auth")
        return embed

    # ------------------------------------------------------------------ Timer
    @discord.ui.button(label="Timer", style=discord.ButtonStyle.primary, emoji="⏳", row=0)
    async def timer_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=themed(self.bot, "Session finished", "Run `/dupe` again to open a fresh panel.", color=Color.ORANGE),
                ephemeral=True,
            )
            return
        if self._timer_running:
            await interaction.response.send_message(
                embed=themed(self.bot, "Timer already running", "Wait for the current countdown to finish.", color=Color.ORANGE),
                ephemeral=True,
            )
            return
        self._timer_running = True
        try:
            await self._run_timer(interaction)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)
        finally:
            self._timer_running = False

    async def _run_timer(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
        profile = first_profile(
            await self.bot.epic.compose_mcp(bearer.access_token, bearer.account_id, "theater0", "QueryProfile")
        )
        expiration = parse_utc(profile.get("profileLockExpiration"))
        if expiration is None:
            embed = self._account_embed(
                "Profile Unlocked",
                f"{Emojis.CHECK} Your profile is already **unlocked**. Press **Start** to arm the dupe.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
            return

        now = datetime.now(timezone.utc)
        remaining = max(0, math.ceil((expiration - now).total_seconds()))
        if remaining <= 0:
            embed = self._account_embed(
                "Profile Unlocked",
                f"{Emojis.CHECK} Your profile is already **unlocked**. Press **Start** to arm the dupe.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
            return

        if remaining > MENU_SECONDS:
            embed = self._account_embed(
                "Lock Lasts Longer Than This Panel",
                f"The profile lock expires <t:{int(expiration.timestamp())}:R> — in **{remaining // 60}m {remaining % 60}s**.\n"
                f"This panel lives for {MENU_SECONDS // 60} minutes, so run `/dupe` again once the timer is under "
                f"{MENU_SECONDS // 60} minutes and press **Timer**.",
                Color.ORANGE,
            )
            await interaction.edit_original_response(embed=embed)
            return

        total = remaining
        started = asyncio.get_running_loop().time()
        embed = self._account_embed("Profile Lock Countdown", "Checking profile lock…", Color.ORANGE)
        await interaction.edit_original_response(embed=embed)
        last_shown: int | None = None

        while True:
            now = datetime.now(timezone.utc)
            remaining = max(0, math.ceil((expiration - now).total_seconds()))
            if asyncio.get_running_loop().time() - started > MENU_SECONDS - 10:
                embed = self._account_embed(
                    "Timer Stopped",
                    "The 15-minute panel window ended before the lock expired. Run `/dupe` again to keep waiting.",
                    Color.RED,
                )
                await self._safe_edit(interaction, embed)
                return
            if remaining <= 0:
                break
            if remaining != last_shown:
                last_shown = remaining
                ratio = 1 - (remaining / max(1, total))
                minutes, seconds = divmod(remaining, 60)
                embed = self._account_embed(
                    "Profile Lock Countdown",
                    f"Waiting **{minutes}m {seconds:02d}s** before you can arm the dupe…\n\n"
                    f"`{progress_bar(ratio)}`  **{int(ratio * 100)}%**\n\n"
                    f"{Emojis.INFO} Press **Start** as soon as the timer reaches zero.",
                    Color.ORANGE,
                )
                await self._safe_edit(interaction, embed)
            await asyncio.sleep(POLL_SECONDS)

        embed = self._account_embed(
            "Profile Unlocked",
            f"{Emojis.CHECK} Your profile has **unlocked**! Press **Start** to arm the dupe.",
            Color.GREEN,
        )
        await self._safe_edit(interaction, embed)

    async def _safe_edit(self, interaction: discord.Interaction, embed: discord.Embed) -> bool:
        try:
            await interaction.edit_original_response(embed=embed)
            return True
        except discord.HTTPException:
            return False

    # ------------------------------------------------------------------ Start
    @discord.ui.button(label="Start", style=discord.ButtonStyle.success, emoji="▶️", row=0)
    async def start_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message(
                embed=themed(self.bot, "Session finished", "Run `/dupe` again to open a fresh panel.", color=Color.ORANGE),
                ephemeral=True,
            )
            return
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
            party = await self.bot.epic.get_party(bearer.access_token, bearer.account_id)
            if not (isinstance(party, dict) and party.get("current")):
                raise NotInHomebaseError()

            await self.bot.epic.compose_mcp(
                bearer.access_token, bearer.account_id, "theater0", "ModifyQuickbar", dict(QUICKBAR_PAYLOAD)
            )
            embed = self._account_embed(
                "Dupe Armed",
                f"{Emojis.CHECK} Quickbar cleared. The host has completed the **Start** step.\n\n"
                "The duper should wait to be kicked from the Storm Shield. The host can then check "
                "that the items were picked up. Use **Stop** to leave the party manually if needed.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)

    # ------------------------------------------------------------------ Stop
    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, emoji="⏹️", row=0)
    async def stop_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            bearer = await self.bot.accounts.bearer(self.owner_id, self.account_id)
            party = await self.bot.epic.get_party(bearer.access_token, bearer.account_id)
            current = party.get("current") if isinstance(party, dict) else None
            if not current:
                raise NotInHomebaseError("You're not in a party right now, so there's nothing to leave.")
            await self.bot.epic.delete_party_member(bearer.access_token, bearer.account_id, current[0]["id"])
            self.finished = True
            for child in self.children:
                if isinstance(child, discord.ui.Button):
                    child.disabled = True
            embed = self._account_embed(
                "Dupe Stopped",
                f"{Emojis.CHECK} You have left the party and **successfully disabled** the dupe.\n"
                "Run `/dupe` again whenever you want a new session.",
                Color.GREEN,
            )
            await interaction.edit_original_response(embed=embed)
            if self.message is not None:
                try:
                    panel_embed = self._account_embed(
                        "Dupe Session Closed",
                        f"{Emojis.CROSS} Session ended by the account owner. Run `/dupe` to start a new one.",
                        Color.GRAY,
                    )
                    await self.message.edit(embed=panel_embed, view=self)
                except discord.HTTPException:
                    pass
        except Exception as exc:  # noqa: BLE001
            await respond_with_error(interaction, exc)


def build_panel_embed(bot: DevBot, display_name: str, avatar: str | None, version: str = "v1") -> discord.Embed:
    embed = themed(
        bot,
        f"Dupe Lab {version} — {discord.utils.escape_markdown(display_name)}",
        "Updated host/duper instructions for the **Timer · Start · Stop** panel. "
        "No per-session login is needed — devBot reuses the saved device auth for the account shown below.",
    )
    embed.set_author(name=display_name, icon_url=avatar)
    embed.set_thumbnail(url=avatar)
    embed.add_field(
        name="If you are the host",
        value=(
            f"{Emojis.REPLY} Start a **Storm Shield Defense (SSD)** and invite your friend.\n"
            f"{Emojis.REPLY} Wait for your friend to drop their items, then pick them up.\n"
            f"{Emojis.REPLY} Press **Start** in the `/dupe` panel."
        ),
        inline=False,
    )
    embed.add_field(
        name="If you are the duper",
        value=(
            f"{Emojis.REPLY} Join your friend's **SSD**.\n"
            f"{Emojis.REPLY} Drop your items and wait until you get kicked."
        ),
        inline=False,
    )
    embed.add_field(
        name="Panel controls",
        value=(
            "**Timer** checks the profile lock. **Start** runs the host's final step. "
            "**Stop** leaves the party manually."
        ),
        inline=False,
    )
    embed.add_field(
        name=f"{Emojis.WARNING} Why a dupe can fail",
        value="\n".join(f"• {reason}" for reason in FAILURE_REASONS)[:1024],
        inline=False,
    )
    embed.add_field(
        name="Good to know",
        value=(
            "Epic controls Save the World validation server-side, so results are never guaranteed. "
            "Use `/dupe version:legacy` for the v2 DestroyWorldItems flow, or `/dupefile` for today's world file."
        ),
        inline=False,
    )
    embed.set_footer(text=f"Dupe Lab v1 • {display_name} • panel expires after 15 minutes")
    return embed


class DupeCog(commands.Cog, name="cogs_dupe"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    @app_commands.command(name="dupe", description="Open v1 host/duper instructions or the v2 legacy flow.")
    @app_commands.describe(version="Which dupe flow to open. Defaults to the v1 Timer/Start/Stop panel.")
    @app_commands.choices(
        version=[
            app_commands.Choice(name="v1 — Timer / Start / Stop panel", value="v1"),
            app_commands.Choice(name="v2 — Legacy DestroyWorldItems flow", value="legacy"),
        ]
    )
    async def dupe(self, interaction: discord.Interaction, version: app_commands.Choice[str] | None = None) -> None:
        choice = version.value if version else "v1"
        if choice == "legacy":
            await send_legacy_panel(self.bot, interaction)
            return

        await interaction.response.defer(thinking=True, ephemeral=False)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = build_panel_embed(self.bot, bearer.display_name, avatar, "v1")
        view = DupePanelView(self.bot, interaction.user.id, bearer.account_id, bearer.display_name, avatar)
        message = await interaction.edit_original_response(embed=embed, view=view)
        view.message = message


async def setup(bot: DevBot) -> None:
    await bot.add_cog(DupeCog(bot))

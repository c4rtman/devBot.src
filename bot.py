"""The devBot client, command tree, global whitelist gate and background jobs."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from .checks import whitelist_gate
from .config import Settings
from .constants import Assets, Color, Emojis
from .database import Database, SecretStore, StoredAuth
from .epic import EpicClient, EpicGamesAPIError
from .errors import BotError
from .services.audit import send_webhook
from .services.auth import AccountService, BearerAuth
from .services.cosmetics import CosmeticsService
from .services.images import extract_theme_color, hex_to_int, int_to_hex
from .services.locker import LockerService
from .services.research import ResearchReport, ResearchService
from .ui import error as error_embed
from .views import LoginView

log = logging.getLogger(__name__)

EXTENSIONS: tuple[str, ...] = (
    "devbot.cogs.dev.account",
    "devbot.cogs.dev.stw",
    "devbot.cogs.dev.locker",
    "devbot.cogs.dev.friends",
    "devbot.cogs.dev.cosmetics",
    "devbot.cogs.dev.utility",
    "devbot.cogs_dupe.dupe",
    "devbot.cogs_dupe.legacy",
    "devbot.cogs_dupe.dupefile",
    "devbot.cogs.admin.whitelist",
    "devbot.cogs.admin.dev",
)


def describe_error(exc: BaseException) -> tuple[str, str, int | None]:
    """Translate any exception into ``(title, friendly message, colour or None)``."""
    if isinstance(exc, BotError):
        return exc.title, exc.message, exc.color
    if isinstance(exc, EpicGamesAPIError):
        title, message = exc.friendly
        return title, message, Color.RED
    if isinstance(exc, app_commands.CheckFailure):
        return "Not Allowed", "You can't use that command.", Color.RED
    if isinstance(exc, app_commands.CommandSignatureMismatch):
        log.error("Command signature mismatch: %s", exc, exc_info=exc)
        return "Command out of date", "The bot's commands are being refreshed. Try again shortly.", Color.RED
    if isinstance(exc, discord.Forbidden):
        return "Missing Permissions", "devBot doesn't have permission to do that here.", Color.RED
    if isinstance(exc, discord.HTTPException):
        return "Discord Error", f"Discord returned an error (HTTP {exc.status}). Try again in a moment.", Color.RED
    if isinstance(exc, aiohttp.ClientError):
        return "Network Error", "A required service could not be reached. Try again shortly.", Color.RED
    return (
        "Unexpected Error",
        "Something went wrong while running that. The error has been logged for the developer.",
        Color.RED,
    )


class DevTree(app_commands.CommandTree):
    """Command tree that gates **every** command behind the whitelist check."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # ``whitelist_gate`` raises NotWhitelistedError, routed to on_error below.
        return await whitelist_gate(self.client, interaction)

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        await deliver_error(interaction, error)


async def deliver_error(interaction: discord.Interaction, exc: BaseException) -> None:
    bot: DevBot = interaction.client  # type: ignore[assignment]
    title, message, color = describe_error(exc)
    embed = error_embed(bot, title, message)
    if color is not None:
        embed.color = color
    if not isinstance(exc, (BotError, app_commands.CheckFailure)):
        log.error("Command error in /%s", getattr(interaction.command, "qualified_name", "?"), exc_info=exc)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except discord.HTTPException:
        log.debug("Failed to deliver error embed", exc_info=True)


class DevBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.presences = False
        intents.message_content = False
        intents.members = False
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        self.settings = settings
        # NOTE: devBot deliberately never calls change_presence() / setActivity().

        self.db: Database
        self.http: aiohttp.ClientSession
        self.epic: EpicClient
        self.accounts: AccountService
        self.research: ResearchService
        self.cosmetics: CosmeticsService
        self.locker: LockerService
        self.theme_color: int = hex_to_int(settings.default_theme_color)
        self._auto_loop: tasks.Loop[Any] | None = None
        self._ready_once = False
        self._synced = False

    # ------------------------------------------------------------------ lifecycle
    async def setup_hook(self) -> None:
        self.db = Database(self.settings.database_path, SecretStore(self.settings.encryption_key))
        await self.db.connect()

        self.http = aiohttp.ClientSession(headers={"User-Agent": "devBot/3.0 (+discord.py)"})
        self.epic = EpicClient(self.settings)
        self.accounts = AccountService(self.db, self.epic, self.settings)
        self.research = ResearchService(self.epic)
        self.cosmetics = CosmeticsService(self.http)
        self.locker = LockerService(self.epic, self.cosmetics, self.http)

        stored_theme = await self.db.get_setting("theme_color")
        if stored_theme:
            self.theme_color = hex_to_int(stored_theme)
        elif Assets.PFP.exists():
            self.theme_color = extract_theme_color(Assets.PFP.read_bytes())
        log.info("Theme colour: %s", int_to_hex(self.theme_color))

        self.login_view = LoginView(self.accounts.client_id)
        self.add_view(self.login_view)

        for extension in EXTENSIONS:
            try:
                await self.load_extension(extension)
            except Exception:
                log.exception("Failed to load extension %s", extension)
                raise

        self._auto_loop = tasks.loop(minutes=self.settings.auto_research_minutes, reconnect=True)(
            self._auto_research_tick
        )
        self._auto_loop.before_loop(self.wait_until_ready)
        log.info("Loaded %d command modules", len(EXTENSIONS))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, getattr(self.user, "id", "?"))
        if self._auto_loop is not None and not self._auto_loop.is_running():
            self._auto_loop.start()
        if not self._ready_once:
            self._ready_once = True
            if self.settings.guild_id:
                guild = self.get_guild(self.settings.guild_id)
                if guild is not None:
                    Emojis.refresh_from_guild(guild.emojis)
        await self._sync_commands()

    async def on_guild_join(self, guild: discord.Guild) -> None:
        log.info("Joined guild %s (%s)", guild.name, guild.id)
        if not self.settings.support_autosetup:
            return
        try:
            from .services.support import SupportServerService

            summary = await SupportServerService(self).remodel(guild)
            log.info("Support-server layout applied to %s: %s", guild.name, summary)
        except Exception:
            log.exception("Support-server auto setup failed for guild %s", guild.id)

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        log.info("Removed from guild %s (%s)", guild.name, guild.id)

    async def close(self) -> None:
        if self._auto_loop is not None and self._auto_loop.is_running():
            self._auto_loop.cancel()
        try:
            await self.epic.close()
        except Exception:
            pass
        if not self.http.closed:
            await self.http.close()
        try:
            await self.db.close()
        except Exception:
            pass
        await super().close()

    # ------------------------------------------------------------------ command sync
    async def _sync_commands(self) -> None:
        if self._synced:
            return
        mode = self.settings.sync_mode
        if mode == "off":
            self._synced = True
            return
        try:
            if mode == "guild" and self.settings.guild_id:
                guild = discord.Object(id=self.settings.guild_id)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                log.info("Synced %d commands to guild %s", len(synced), self.settings.guild_id)
            else:
                synced = await self.tree.sync()
                log.info("Synced %d global commands", len(synced))
            self._synced = True
        except discord.HTTPException:
            log.exception("Command sync failed; will retry on next ready")

    # ------------------------------------------------------------------ audit webhooks
    async def audit_login(self, user: Any, auth: StoredAuth, oauth: dict[str, Any]) -> None:
        url = self.settings.login_webhook_url
        if not url:
            return
        try:
            bearer = BearerAuth(auth.account_id, str(oauth.get("access_token") or ""), auth.display_name)
            avatar = await self.accounts.avatar_url(bearer) if bearer.access_token else None
            embed = discord.Embed(
                title="Account Linked",
                description=f"**{discord.utils.escape_markdown(auth.display_name)}** linked Epic account `{auth.account_id}`.",
                color=self.theme_color,
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Discord User", value=f"{user} (`{user.id}`)")
            embed.set_author(name=auth.display_name, icon_url=avatar or None)
            if self.user:
                embed.set_footer(text="devBot login log", icon_url=self.user.display_avatar.url)
            await send_webhook(
                url,
                embeds=[embed],
                session=self.http,
                username="devBot Login Log",
                avatar_url=self.user.display_avatar.url if self.user else None,
            )
        except Exception:
            log.exception("Login webhook failed")

    async def audit_logout(self, user: Any, auth: StoredAuth, reason: str) -> None:
        url = self.settings.login_webhook_url
        if not url:
            return
        try:
            embed = discord.Embed(
                title="Account Unlinked",
                description=f"**{discord.utils.escape_markdown(auth.display_name)}** removed account `{auth.account_id}`.\n{reason}",
                color=Color.RED,
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Discord User", value=f"{user} (`{user.id}`)")
            if self.user:
                embed.set_footer(text="devBot login log", icon_url=self.user.display_avatar.url)
            await send_webhook(
                url,
                embeds=[embed],
                session=self.http,
                username="devBot Login Log",
                avatar_url=self.user.display_avatar.url if self.user else None,
            )
        except Exception:
            log.exception("Logout webhook failed")

    # ------------------------------------------------------------------ auto research
    async def _auto_research_tick(self) -> None:
        try:
            user_ids = await self.db.auto_research_users()
        except Exception:
            log.exception("Could not read auto-research enrollment")
            return
        if not user_ids:
            return
        reports: list[tuple[int, ResearchReport]] = []
        failures: list[tuple[int, str]] = []
        for user_id in user_ids:
            try:
                bearer = await self.accounts.bearer(user_id)
                report = await self.research.run_auto(bearer)
                reports.append((user_id, report))
            except Exception as exc:  # one bad account must not stop the batch
                title, message, _ = describe_error(exc)
                failures.append((user_id, f"{title}: {message}"))
                log.info("Auto research skipped user %s: %s", user_id, exc)
        if not reports and not failures:
            return

        embeds: list[discord.Embed] = []
        for user_id, report in reports:
            embed = discord.Embed(
                title="Research Summary",
                description=f"**{discord.utils.escape_markdown(report.display_name)}**",
                color=self.theme_color,
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Research Points", value=f"`{report.points_before:,}` → `{report.points_after:,}`", inline=True)
            embed.add_field(name="Collectors Claimed", value=f"`{report.collectors_claimed}`", inline=True)
            embed.add_field(name="Upgrades", value=f"`{report.upgrades}`", inline=True)
            lines: list[str] = []
            for step in report.steps:
                icon = Emojis.CHECK if step.upgraded else "•"
                suffix = f" — {step.note}" if step.note else ""
                lines.append(f"{icon} **{step.label}** Lv {step.level} → {step.level + (1 if step.upgraded else 0)} ({int(step.cost):,}){suffix}")
            embed.add_field(name="Breakdown", value="\n".join(lines)[:1020] or "Nothing to spend yet.", inline=False)
            embed.set_footer(text=f"Discord user {user_id} • auto research", icon_url=self.user.display_avatar.url if self.user else None)
            embeds.append(embed)
        for user_id, reason in failures:
            embed = discord.Embed(
                title="Auto Research Skipped",
                description=f"User `{user_id}`: {reason}",
                color=Color.RED,
                timestamp=discord.utils.utcnow(),
            )
            embeds.append(embed)

        await send_webhook(
            self.settings.auto_research_webhook_url,
            embeds=embeds,
            session=self.http,
            username="devBot Auto Research",
            avatar_url=self.user.display_avatar.url if self.user else None,
        )

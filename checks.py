"""Access-control helpers shared by the command tree and individual commands."""

from __future__ import annotations

import discord
from discord import app_commands

from .errors import NotDeveloperError, NotWhitelistedError


def is_developer(bot, user_id: int) -> bool:
    """The configured ``DEV_ID`` always bypasses whitelist and dev-only gates."""
    return bool(bot.settings.dev_id) and user_id == bot.settings.dev_id


async def whitelist_gate(bot, interaction: discord.Interaction) -> bool:
    """Global gate applied by :class:`DevTree` to **every** application command.

    * Developers (``DEV_ID``) always pass.
    * When whitelist mode is **off** (the default) everyone passes.
    * When whitelist mode is **on**, only users stored in the whitelist pass.
    """
    user = interaction.user
    if not isinstance(user, discord.abc.User):  # e.g. interactions from DMs with partial data
        raise NotWhitelistedError()
    if is_developer(bot, user.id):
        return True
    if not await bot.db.whitelist_mode_enabled():
        return True
    if await bot.db.is_whitelisted(user.id):
        return True
    raise NotWhitelistedError()


def developer_only() -> app_commands.Check:
    """Decorator for commands that only ``DEV_ID`` may run."""

    async def predicate(interaction: discord.Interaction) -> bool:
        if is_developer(interaction.client, interaction.user.id):
            return True
        raise NotDeveloperError()

    return app_commands.check(predicate)


async def require_whitelisted(interaction: discord.Interaction) -> None:
    """Explicit per-command gate for components/modals that bypass the tree."""
    await whitelist_gate(interaction.client, interaction)

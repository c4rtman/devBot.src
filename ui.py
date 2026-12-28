"""Embed factory — every devBot response is rebuilt from these helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import discord

from .constants import Assets, Color, Emojis


def theme_color(bot: Any) -> int:
    """The bot's accent colour (sampled from its PFP, overridable in settings)."""
    try:
        return int(getattr(bot, "theme_color", Color.PORTAL))
    except Exception:
        return Color.PORTAL


def bot_avatar(bot: Any) -> str | None:
    user = getattr(bot, "user", None)
    return str(user.display_avatar.url) if user and user.display_avatar else None


def base_embed(
    bot: Any,
    *,
    title: str | None = None,
    description: str | None = None,
    color: int | None = None,
    url: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        description=description,
        color=theme_color(bot) if color is None else color,
        url=url,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_footer(text="devBot • Fortnite utility suite", icon_url=bot_avatar(bot))
    return embed


def success(bot: Any, title: str, description: str | None = None, **kwargs: Any) -> discord.Embed:
    embed = base_embed(bot, title=title, description=description, color=Color.GREEN, **kwargs)
    return embed


def error(bot: Any, title: str, description: str | None = None, **kwargs: Any) -> discord.Embed:
    return base_embed(bot, title=title, description=description, color=Color.RED, **kwargs)


def info(bot: Any, title: str, description: str | None = None, **kwargs: Any) -> discord.Embed:
    return base_embed(bot, title=title, description=description, **kwargs)


def themed(bot: Any, title: str | None = None, description: str | None = None, **kwargs: Any) -> discord.Embed:
    return base_embed(bot, title=title, description=description, **kwargs)


def account_author(embed: discord.Embed, display_name: str, icon_url: str | None = None) -> discord.Embed:
    embed.set_author(name=display_name, icon_url=icon_url or None)
    return embed


def login_embed(bot: Any, title: str, description: str) -> discord.Embed:
    """Themed login embed using the PFP-derived colour and the auth-code banner."""
    embed = base_embed(bot, title=title, description=description)
    embed.set_image(url="attachment://authCode.png")
    return embed


__all__ = [
    "Assets",
    "Color",
    "Emojis",
    "account_author",
    "base_embed",
    "bot_avatar",
    "error",
    "info",
    "login_embed",
    "success",
    "theme_color",
    "themed",
]

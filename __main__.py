"""Entry point: ``python -m devbot``."""

from __future__ import annotations

import asyncio
import logging
import sys

from .bot import DevBot
from .config import ConfigError, load_settings


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("discord.http").setLevel(logging.WARNING)
    logging.getLogger("discord.gateway").setLevel(logging.WARNING)


async def _run() -> None:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"\n[devBot] Configuration error:\n{exc}\n")
        print("Copy .env.example to .env and fill in the required values, then run again.")
        raise SystemExit(2) from exc

    _configure_logging(settings.log_level)
    log = logging.getLogger("devbot")
    for note in settings.warnings:
        log.warning("Config: %s", note)

    bot = DevBot(settings)
    try:
        await bot.start(settings.discord_token)
    finally:
        if not bot.is_closed():
            await bot.close()


def main() -> None:
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        print("\n[devBot] Shutting down…")


if __name__ == "__main__":
    main()

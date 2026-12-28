"""Party tricks, V-Bucks summary and raw MCP access."""

from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from ...constants import ACHIEVEMENT_ICONS, Assets, Color, CURRENCY_TYPES, Emojis
from ...epic import FortniteProfile, McpOperation, first_profile, item_attributes, iter_items, stats_attributes
from ...errors import InvalidPayloadError, NotInPartyError, UnknownEndpointError
from ...services.auth import BearerAuth
from ...ui import success, themed

if TYPE_CHECKING:
    from ...bot import DevBot


async def current_party(bot: DevBot, bearer: BearerAuth) -> dict[str, Any]:
    data = await bot.epic.get_party(bearer.access_token, bearer.account_id)
    current = data.get("current") if isinstance(data, dict) else None
    if not current:
        raise NotInPartyError()
    return current[0]


async def operation_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    needle = current.lower()
    names = [op.value for op in McpOperation]
    return [app_commands.Choice(name=n, value=n) for n in names if needle in n.lower()][:25]


async def profile_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    needle = current.lower()
    names = [p.value for p in FortniteProfile]
    return [app_commands.Choice(name=n, value=n) for n in names if needle in n.lower()][:25]


class UtilityCog(commands.Cog, name="dev-utility"):
    def __init__(self, bot: DevBot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------ /vbucks
    @app_commands.command(name="vbucks", description="Show a V-Bucks balance breakdown for your account.")
    async def vbucks(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        response = await self.bot.epic.compose_mcp(
            bearer.access_token, bearer.account_id, "common_core", "QueryProfile"
        )
        profile = first_profile(response)
        attributes = stats_attributes(profile)

        currencies: list[tuple[str, int, str]] = []
        for _, item in iter_items(profile):
            template = str(item.get("templateId") or "")
            if not template.startswith("Currency:Mtx"):
                continue
            attrs = item_attributes(item)
            label = CURRENCY_TYPES.get(template, template.split(":", 1)[-1])
            if "Purchased" in template and attrs.get("platform"):
                label = f"{attrs['platform']} — {label}"
            currencies.append((label, int(float(item.get("quantity") or 0)), template))
        currencies.sort(key=lambda entry: -entry[1])
        total = sum(entry[1] for entry in currencies)

        spent = 0
        purchases = attributes.get("in_app_purchases")
        counts = purchases.get("fulfillmentCounts") if isinstance(purchases, dict) else None
        if isinstance(counts, dict):
            for key, value in counts.items():
                if not str(key).startswith("FN_"):
                    continue
                parts = str(key).split("_")
                if len(parts) > 1 and parts[1].isdigit():
                    spent += int(parts[1]) * int(value or 0)

        avatar = await self.bot.accounts.avatar_url(bearer)
        embed = themed(self.bot, "V-Bucks Summary", f"Wallet overview for **{bearer.display_name}**")
        embed.set_author(name=bearer.display_name, icon_url=avatar)
        embed.set_thumbnail(url="https://fortnite-api.com/images/vbuck.png")
        embed.add_field(name="Total Balance", value=f"**{total:,}** V-Bucks", inline=True)
        embed.add_field(name="Lifetime Spent", value=f"`{spent:,}` V-Bucks", inline=True)
        embed.add_field(name="Current Platform", value=f"`{attributes.get('current_mtx_platform') or 'Unknown'}`", inline=True)
        if currencies:
            embed.add_field(
                name="Balances",
                value="\n".join(f"**{amount:,}** — {label}" for label, amount, _ in currencies)[:1024],
                inline=False,
            )
        else:
            embed.add_field(name="Balances", value="No V-Bucks entries found on this account.", inline=False)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /leave
    @app_commands.command(name="leave", description="Leave your current Fortnite party.")
    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        party = await current_party(self.bot, bearer)
        await self.bot.epic.delete_party_member(bearer.access_token, bearer.account_id, party["id"])
        embed = success(self.bot, f"{Emojis.CHECK} Party Left", f"**{bearer.display_name}** is no longer in the party.")
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /ghostequip
    @app_commands.command(name="ghostequip", description="Equip any Battle Royale cosmetic in your lobby (visual only).")
    @app_commands.describe(kind="Cosmetic slot to spoof.", name="Cosmetic name to search for.")
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="Outfit", value="outfit"),
            app_commands.Choice(name="Back Bling", value="backpack"),
            app_commands.Choice(name="Pickaxe", value="pickaxe"),
            app_commands.Choice(name="Emote", value="emote"),
        ]
    )
    async def ghostequip(self, interaction: discord.Interaction, kind: app_commands.Choice[str], name: str) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        cosmetic = await self.bot.cosmetics.search_cosmetic(name)
        party = await current_party(self.bot, bearer)

        if kind.value == "emote":
            value = json.dumps(
                {"FrontendEmote": {"emoteItemDef": f"/Game/Athena/Items/Cosmetics/Dances/{cosmetic.id}.{cosmetic.id}", "emoteSection": -2}}
            )
            update = {"Default:FrontendEmote_j": value}
        else:
            folder = {"outfit": "Characters", "backpack": "Backpacks", "pickaxe": "Pickaxes"}[kind.value]
            asset = f"/Game/Athena/Items/Cosmetics/{folder}/{cosmetic.id}.{cosmetic.id}"
            loadout: dict[str, str] = {}
            if kind.value == "outfit":
                loadout["characterDef"] = asset
            elif kind.value == "backpack":
                loadout["backpackDef"] = asset
            else:
                loadout["pickaxeDef"] = asset
            update = {"Default:AthenaCosmeticLoadout_j": json.dumps({"AthenaCosmeticLoadout": loadout})}

        await self.bot.epic.patch_party_meta(bearer.access_token, bearer.account_id, party["id"], update, revision=1)
        embed = success(
            self.bot,
            f"{Emojis.CHECK} Ghost Equip Applied",
            f"**{cosmetic.name}** ({kind.name}) is now shown in your lobby.\n"
            "Only other players see it — your real locker never changes.",
        )
        embed.set_author(name=bearer.display_name)
        embed.set_thumbnail(url=cosmetic.icon)
        await interaction.edit_original_response(embed=embed)

    # ------------------------------------------------------------------ /fakelevel
    @app_commands.command(name="fakelevel", description="Spoof your Battle Royale level in the lobby (visual only).")
    @app_commands.describe(level="Level to display, 1–999.")
    async def fakelevel(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 999]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        party = await current_party(self.bot, bearer)
        update = {"Default:AthenaBannerInfo_j": json.dumps({"AthenaBannerInfo": {"seasonLevel": str(level)}})}
        await self.bot.epic.patch_party_meta(bearer.access_token, bearer.account_id, party["id"], update, revision=1)
        embed = success(self.bot, f"{Emojis.CHECK} Fake Level Applied", f"Your lobby now displays **Level {level}**.")
        embed.set_author(name=bearer.display_name)
        file = discord.File(Assets.XP, filename="fortniteXp.png")
        embed.set_thumbnail(url="attachment://fortniteXp.png")
        await interaction.edit_original_response(embed=embed, attachments=[file])

    # ------------------------------------------------------------------ /fakecrownwins
    @app_commands.command(name="fakecrownwins", description="Spoof your Crown Wins and Royal Royales in the lobby (visual only).")
    @app_commands.describe(crowns="Crown wins to display, 0–99999.")
    async def fakecrownwins(self, interaction: discord.Interaction, crowns: app_commands.Range[int, 0, 99999]) -> None:
        await interaction.response.defer(thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        party = await current_party(self.bot, bearer)
        stats = [
            {"statName": "TotalVictoryCrowns", "statValue": str(crowns)},
            {"statName": "TotalRoyalRoyales", "statValue": str(crowns)},
            {"statName": "HasCrown", "statValue": 1},
        ]
        update = {"Default:AthenaCosmeticLoadout_j": json.dumps({"AthenaCosmeticLoadout": {"cosmeticStats": stats}})}
        await self.bot.epic.patch_party_meta(bearer.access_token, bearer.account_id, party["id"], update, revision=1)
        embed = success(
            self.bot, f"{Emojis.CHECK} Fake Crown Wins Applied", f"Your lobby now displays **{crowns:,}** crown wins."
        )
        embed.set_author(name=bearer.display_name)
        file = discord.File(Assets.CROWN, filename="fortniteCrown.png")
        embed.set_thumbnail(url="attachment://fortniteCrown.png")
        await interaction.edit_original_response(embed=embed, attachments=[file])

    # ------------------------------------------------------------------ /composemcp
    @app_commands.command(name="composemcp", description="Send a raw MCP operation to Epic and inspect the JSON response.")
    @app_commands.describe(
        operation="MCP operation name.",
        profile="Fortnite profile id.",
        route="Gateway route.",
        payload="Optional JSON object payload.",
    )
    @app_commands.autocomplete(operation=operation_autocomplete, profile=profile_autocomplete)
    @app_commands.choices(
        route=[
            app_commands.Choice(name="Client", value="client"),
            app_commands.Choice(name="Dedicated Server", value="dedicated_server"),
            app_commands.Choice(name="Public", value="public"),
        ]
    )
    async def composemcp(
        self,
        interaction: discord.Interaction,
        operation: str,
        profile: str,
        route: app_commands.Choice[str],
        payload: str | None = None,
    ) -> None:
        known_ops = {op.value for op in McpOperation}
        if operation not in known_ops:
            raise UnknownEndpointError(f"**{operation}** is not in the MCP operation catalogue.")
        known_profiles = {p.value for p in FortniteProfile}
        if profile not in known_profiles:
            raise InvalidPayloadError(f"**{profile}** is not a known Fortnite profile.")
        body: dict[str, Any] = {}
        if payload:
            try:
                parsed = json.loads(payload)
            except json.JSONDecodeError as exc:
                raise InvalidPayloadError(f"Payload is not valid JSON: `{exc.msg}` (column {exc.colno}).") from exc
            if not isinstance(parsed, dict):
                raise InvalidPayloadError("The payload must be a JSON object, for example `{\"key\": \"value\"}`.")
            body = parsed

        await interaction.response.defer(ephemeral=True, thinking=True)
        bearer = await self.bot.accounts.bearer(interaction.user.id)
        data = await self.bot.epic.compose_mcp(
            bearer.access_token, bearer.account_id, profile, operation, body, route.value
        )
        pretty = json.dumps(data, indent=4, ensure_ascii=False)
        embed = themed(
            self.bot,
            f"{Emojis.CHECK} {operation}",
            f"Profile `{profile}` on the **{route.name}** route responded successfully.",
        )
        embed.add_field(name="Account", value=f"`{bearer.display_name}`", inline=True)
        embed.add_field(name="Response size", value=f"`{len(pretty):,}` chars", inline=True)
        if len(pretty) <= 1200:
            embed.add_field(name="Response", value=f"```json\n{pretty}\n```"[:1024], inline=False)
            await interaction.edit_original_response(embed=embed)
        else:
            file = discord.File(io.BytesIO(pretty.encode("utf-8")), filename="response.json")
            await interaction.edit_original_response(embed=embed, attachments=[file])


async def setup(bot: DevBot) -> None:
    await bot.add_cog(UtilityCog(bot))

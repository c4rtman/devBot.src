"""fortnite-api.com lookups: cosmetic search, the full cosmetic catalogue, playlists."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import aiohttp

from ..epic.endpoints import COSMETIC_ICON_URL, FORTNITE_API_BASE
from ..errors import BotError, CosmeticNotFoundError, PlaylistNotFoundError
from .http import HttpJsonError, get_json

log = logging.getLogger(__name__)

RARITY_COLORS: dict[str, int] = {
    "common": 0xB1B5B6,
    "uncommon": 0x4CAF50,
    "rare": 0x2196F3,
    "epic": 0x9C27B0,
    "legendary": 0xFF9800,
    "mythic": 0xFFD700,
    "exotic": 0xFFD700,
    "icon": 0x29B6F6,
    "shadow": 0x455A64,
    "marvel": 0xE53935,
    "dc": 0x1E88E5,
    "dark": 0x37474F,
    "starwars": 0xFFC107,
    "frozen": 0x4DD0E1,
    "lava": 0xFF5722,
    "slurp": 0x66BB6A,
    "gaminglegends": 0xAB47BC,
    "crew": 0x00BCD4,
    "unattainable": 0x9E9E9E,
}

TYPE_LABELS: dict[str, str] = {
    "outfit": "Outfit",
    "backpack": "Back Bling",
    "pickaxe": "Harvesting Tool",
    "emote": "Emote",
    "glider": "Glider",
    "contrail": "Contrail",
    "wrap": "Wrap",
    "loadingscreen": "Loading Screen",
    "music": "Music Pack",
}


@dataclass(slots=True, frozen=True)
class Cosmetic:
    id: str
    name: str
    description: str
    type: str
    rarity: str
    icon: str
    series: str | None = None
    introduction: str | None = None

    @property
    def rarity_color(self) -> int:
        return RARITY_COLORS.get(self.rarity.lower(), RARITY_COLORS["common"])


@dataclass(slots=True, frozen=True)
class CosmeticMeta:
    id: str
    name: str
    rarity: str
    type: str

    @property
    def icon_url(self) -> str:
        return COSMETIC_ICON_URL.format(cosmetic_id=self.id)


@dataclass(slots=True, frozen=True)
class Playlist:
    id: str
    name: str
    sub_name: str | None
    description: str | None
    showcase: str | None


def cosmetic_icon_url(cosmetic_id: str) -> str:
    return COSMETIC_ICON_URL.format(cosmetic_id=cosmetic_id)


class CosmeticsService:
    """TTL-free in-memory cache over fortnite-api.com (data changes only on patches)."""

    def __init__(self, session: aiohttp.ClientSession, *, base_url: str = FORTNITE_API_BASE) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._catalogue: dict[str, CosmeticMeta] | None = None
        self._catalogue_lock = asyncio.Lock()

    async def search_cosmetic(self, name: str, *, kind: str | None = None) -> Cosmetic:
        query = name.strip()
        if not query:
            raise CosmeticNotFoundError("Give me a cosmetic name to look up.")
        params: dict[str, Any] = {"name": query}
        if kind:
            params["type"] = kind
        try:
            payload = await get_json(
                self._session, f"{self._base_url}/v2/cosmetics/br/search", params=params
            )
        except HttpJsonError as exc:
            if exc.status == 404:
                raise CosmeticNotFoundError(f"No Battle Royale cosmetic matches **{query}**.") from exc
            raise BotError(f"fortnite-api.com returned HTTP {exc.status}. Try again in a moment.", title="Cosmetic lookup failed") from exc
        except aiohttp.ClientError as exc:
            raise BotError("fortnite-api.com could not be reached. Try again in a moment.", title="Cosmetic lookup failed") from exc

        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise CosmeticNotFoundError(f"No Battle Royale cosmetic matches **{query}**.")
        return _cosmetic_from_api(data)

    async def catalogue(self) -> dict[str, CosmeticMeta]:
        """Full BR cosmetic list keyed by cosmetic id (empty dict if unavailable)."""
        if self._catalogue is not None:
            return self._catalogue
        async with self._catalogue_lock:
            if self._catalogue is not None:
                return self._catalogue
            result: dict[str, CosmeticMeta] = {}
            try:
                payload = await get_json(self._session, f"{self._base_url}/v2/cosmetics/br", timeout=45.0)
                entries = payload.get("data") if isinstance(payload, dict) else None
                if isinstance(entries, list):
                    for entry in entries:
                        if not isinstance(entry, dict) or not entry.get("id"):
                            continue
                        rarity = entry.get("rarity") or {}
                        type_info = entry.get("type") or {}
                        result[str(entry["id"]).lower()] = CosmeticMeta(
                            id=str(entry["id"]),
                            name=str(entry.get("name") or entry["id"]),
                            rarity=str(rarity.get("value") if isinstance(rarity, dict) else "common"),
                            type=str(type_info.get("value") if isinstance(type_info, dict) else ""),
                        )
            except (HttpJsonError, aiohttp.ClientError) as exc:
                log.warning("Cosmetic catalogue unavailable: %s", exc)
            self._catalogue = result
            return result

    async def find_playlist(self, name: str) -> Playlist:
        query = name.strip()
        if not query:
            raise PlaylistNotFoundError("Give me a playlist name to search for.")
        try:
            payload = await get_json(
                self._session, f"{self._base_url}/v1/playlists", params={"name": query}
            )
        except HttpJsonError as exc:
            if exc.status == 404:
                raise PlaylistNotFoundError(f"No playlist matches **{query}**.") from exc
            raise BotError(f"fortnite-api.com returned HTTP {exc.status}.", title="Playlist lookup failed") from exc
        except aiohttp.ClientError as exc:
            raise BotError("fortnite-api.com could not be reached.", title="Playlist lookup failed") from exc

        entries = payload.get("data") if isinstance(payload, dict) else None
        playlists: list[dict[str, Any]] = []
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                entry_name = str(entry.get("name") or "")
                if entry_name.lower() == query.lower():
                    playlists.append(entry)
                elif entry_name.lower().startswith(query.lower()):
                    playlists.append(entry)
        if not playlists:
            raise PlaylistNotFoundError(f"No playlist matches **{query}**.")
        with_showcase = [p for p in playlists if (p.get("images") or {}).get("showcase")]
        chosen = with_showcase[0] if with_showcase else playlists[0]
        return Playlist(
            id=str(chosen.get("id") or ""),
            name=str(chosen.get("name") or query),
            sub_name=chosen.get("subName"),
            description=chosen.get("description"),
            showcase=(chosen.get("images") or {}).get("showcase"),
        )


def _cosmetic_from_api(data: dict[str, Any]) -> Cosmetic:
    rarity = data.get("rarity") or {}
    type_info = data.get("type") or {}
    series = data.get("series") or {}
    introduction = data.get("introduction") or {}
    images = data.get("images") or {}
    return Cosmetic(
        id=str(data.get("id") or ""),
        name=str(data.get("name") or data.get("id") or "Unknown"),
        description=str(data.get("description") or ""),
        type=str(type_info.get("value") if isinstance(type_info, dict) else ""),
        rarity=str(rarity.get("value") if isinstance(rarity, dict) else "common"),
        icon=str(images.get("icon") or cosmetic_icon_url(str(data.get("id") or ""))),
        series=str(series.get("value")) if isinstance(series, dict) and series.get("value") else None,
        introduction=str(introduction.get("text")) if isinstance(introduction, dict) and introduction.get("text") else None,
    )

"""Battle Royale locker: read the athena profile, filter it, and render it to a PNG sheet."""

from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import dataclass

import aiohttp
from PIL import Image, ImageDraw, ImageFont

from ..constants import ASSETS_DIR, FONT_DISPLAY
from ..epic import EpicClient, first_profile, item_attributes, iter_items
from .auth import BearerAuth
from .cosmetics import RARITY_COLORS, TYPE_LABELS, CosmeticsService, cosmetic_icon_url
from .http import get_bytes

log = logging.getLogger(__name__)

ATHENA_TYPES: dict[str, str] = {
    "AthenaCharacter": "outfit",
    "AthenaBackpack": "backpack",
    "AthenaPickaxe": "pickaxe",
    "AthenaDance": "emote",
    "AthenaGlider": "glider",
    "AthenaSkyDiveContrail": "contrail",
    "AthenaItemWrap": "wrap",
    "AthenaLoadingScreen": "loadingscreen",
    "AthenaMusicPack": "music",
}

TYPE_ORDER: tuple[str, ...] = ("outfit", "backpack", "pickaxe", "emote", "glider", "contrail", "wrap", "loadingscreen", "music")
RARITY_ORDER: dict[str, int] = {
    "common": 0,
    "uncommon": 1,
    "rare": 2,
    "epic": 3,
    "legendary": 4,
    "mythic": 5,
    "exotic": 6,
    "icon": 7,
    "shadow": 7,
    "marvel": 7,
    "dc": 7,
    "starwars": 7,
    "dark": 7,
    "frozen": 7,
    "lava": 7,
    "slurp": 7,
    "gaminglegends": 7,
    "crew": 7,
}

PAGE_COLUMNS = 4
PAGE_ROWS = 4
PER_PAGE = PAGE_COLUMNS * PAGE_ROWS

# Canvas geometry
TILE_W, TILE_H = 286, 312
GAP = 18
MARGIN = 36
HEADER_H = 126
FOOTER_H = 46
CANVAS_W = MARGIN * 2 + PAGE_COLUMNS * TILE_W + (PAGE_COLUMNS - 1) * GAP
CANVAS_H = HEADER_H + PAGE_ROWS * TILE_H + (PAGE_ROWS - 1) * GAP + FOOTER_H + MARGIN


@dataclass(slots=True, frozen=True)
class LockerCosmetic:
    id: str
    template_id: str
    type_key: str
    type_label: str
    name: str
    rarity: str
    icon_url: str
    favourite: bool = False
    quantity: int = 1

    @property
    def rarity_color(self) -> int:
        return RARITY_COLORS.get(self.rarity, RARITY_COLORS["common"])


def _pretty_id(cosmetic_id: str) -> str:
    text = cosmetic_id
    for prefix in ("cid_", "bid_", "pickaxe_id_", "eid_", "glider_", "trail_", "wrap_", "lsid_", "musicpack_"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    return text.replace("_", " ").title()


def _load_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(FONT_DISPLAY), size)
    except Exception:
        try:
            return ImageFont.load_default(size)
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()


class LockerService:
    def __init__(self, epic: EpicClient, cosmetics: CosmeticsService, session: aiohttp.ClientSession) -> None:
        self._epic = epic
        self._cosmetics = cosmetics
        self._session = session
        self._icon_cache: dict[str, bytes] = {}

    # ------------------------------------------------------------------ data
    async def fetch(self, bearer: BearerAuth) -> list[LockerCosmetic]:
        response = await self._epic.compose_mcp(
            bearer.access_token, bearer.account_id, "athena", "QueryProfile"
        )
        profile = first_profile(response)
        catalogue = await self._cosmetics.catalogue()

        seen: set[tuple[str, str]] = set()
        results: list[LockerCosmetic] = []
        for _, item in iter_items(profile):
            template = str(item.get("templateId") or "")
            if ":" not in template:
                continue
            kind, cosmetic_id = template.split(":", 1)
            type_key = ATHENA_TYPES.get(kind)
            if type_key is None:
                continue
            key = (type_key, cosmetic_id.lower())
            if key in seen:
                continue
            seen.add(key)

            meta = catalogue.get(cosmetic_id.lower())
            attributes = item_attributes(item)
            results.append(
                LockerCosmetic(
                    id=cosmetic_id,
                    template_id=template,
                    type_key=type_key,
                    type_label=TYPE_LABELS.get(type_key, type_key.title()),
                    name=meta.name if meta else _pretty_id(cosmetic_id),
                    rarity=meta.rarity if meta else "common",
                    icon_url=cosmetic_icon_url(cosmetic_id.lower()),
                    favourite=bool(attributes.get("favorite") or attributes.get("favourite")),
                    quantity=int(item.get("quantity") or 1),
                )
            )

        results.sort(key=lambda c: (TYPE_ORDER.index(c.type_key), -RARITY_ORDER.get(c.rarity, 0), c.name.lower()))
        return results

    @staticmethod
    def filter(
        cosmetics: list[LockerCosmetic],
        *,
        type_key: str = "all",
        rarity: str | None = None,
        search: str | None = None,
        favourites_only: bool = False,
    ) -> list[LockerCosmetic]:
        selected = cosmetics
        if type_key and type_key != "all":
            selected = [c for c in selected if c.type_key == type_key]
        if rarity:
            selected = [c for c in selected if c.rarity.lower() == rarity.lower()]
        if favourites_only:
            selected = [c for c in selected if c.favourite]
        if search:
            needle = search.strip().lower()
            selected = [c for c in selected if needle in c.name.lower() or needle in c.id.lower()]
        return selected

    # ------------------------------------------------------------------ icons
    async def fetch_icons(self, cosmetics: list[LockerCosmetic]) -> dict[str, bytes]:
        missing = [c for c in cosmetics if c.icon_url not in self._icon_cache]
        if missing:
            semaphore = asyncio.Semaphore(8)

            async def _load(url: str) -> None:
                async with semaphore:
                    try:
                        self._icon_cache[url] = await get_bytes(self._session, url, timeout=15.0)
                    except Exception as exc:  # missing icons just render as placeholders
                        log.debug("Icon fetch failed for %s: %s", url, exc)

            await asyncio.gather(*(_load(c.icon_url) for c in missing))
        return {c.icon_url: self._icon_cache[c.icon_url] for c in cosmetics if c.icon_url in self._icon_cache}

    # ------------------------------------------------------------------ rendering
    async def render_page(
        self,
        cosmetics: list[LockerCosmetic],
        *,
        title: str,
        subtitle: str,
    ) -> bytes:
        icons = await self.fetch_icons(cosmetics)
        return await asyncio.to_thread(_draw_locker_page, cosmetics, icons, title, subtitle)


def _load_background() -> Image.Image:
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (12, 15, 22, 255))
    background_path = ASSETS_DIR / "images" / "background.png"
    try:
        background = Image.open(background_path).convert("RGBA").resize((CANVAS_W, CANVAS_H))
        canvas = Image.alpha_composite(background, Image.new("RGBA", (CANVAS_W, CANVAS_H), (10, 13, 20, 150)))
    except Exception:
        pass
    return canvas


def _draw_locker_page(
    cosmetics: list[LockerCosmetic],
    icons: dict[str, bytes],
    title: str,
    subtitle: str,
) -> bytes:
    canvas = _load_background()
    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(44)
    font_sub = _load_font(20)
    font_name = _load_font(19)
    font_small = _load_font(14)

    draw.text((MARGIN, 28), title[:42], font=font_title, fill=(248, 227, 177, 255))
    draw.text((MARGIN, 82), subtitle[:96], font=font_sub, fill=(159, 200, 210, 255))
    draw.line((MARGIN, HEADER_H - 10, CANVAS_W - MARGIN, HEADER_H - 10), fill=(159, 200, 210, 110), width=2)

    for index, cosmetic in enumerate(cosmetics[:PER_PAGE]):
        column, row = index % PAGE_COLUMNS, index // PAGE_COLUMNS
        left = MARGIN + column * (TILE_W + GAP)
        top = HEADER_H + row * (TILE_H + GAP)
        rarity_rgb = _to_rgb(cosmetic.rarity_color)

        draw.rounded_rectangle(
            (left, top, left + TILE_W, top + TILE_H),
            radius=18,
            fill=(22, 27, 38, 235),
            outline=(*rarity_rgb, 255),
            width=3,
        )
        # Rarity ribbon along the top of the tile.
        draw.rounded_rectangle((left + 3, top + 3, left + TILE_W - 3, top + 13), radius=6, fill=(*rarity_rgb, 255))

        icon_bytes = icons.get(cosmetic.icon_url)
        icon_size = 214
        icon_left = left + (TILE_W - icon_size) // 2
        icon_top = top + 26
        if icon_bytes:
            try:
                icon = Image.open(io.BytesIO(icon_bytes)).convert("RGBA").resize((icon_size, icon_size))
                canvas.alpha_composite(icon, (icon_left, icon_top))
            except Exception:
                draw.rounded_rectangle(
                    (icon_left, icon_top, icon_left + icon_size, icon_top + icon_size), radius=14, fill=(40, 46, 60, 255)
                )
        else:
            draw.rounded_rectangle(
                (icon_left, icon_top, icon_left + icon_size, icon_top + icon_size), radius=14, fill=(40, 46, 60, 255)
            )
            draw.text(
                (left + TILE_W // 2, icon_top + icon_size // 2),
                cosmetic.type_label[:3].upper(),
                font=font_title,
                fill=(120, 132, 150, 255),
                anchor="mm",
            )

        name = cosmetic.name if len(cosmetic.name) <= 25 else cosmetic.name[:24] + "…"
        draw.text(
            (left + TILE_W // 2, top + 252),
            name,
            font=font_name,
            fill=(240, 243, 250, 255),
            anchor="ma",
        )
        label = cosmetic.rarity.title()
        if cosmetic.favourite:
            label += "  ★"
        draw.text(
            (left + TILE_W // 2, top + 280),
            label,
            font=font_small,
            fill=(*rarity_rgb, 255),
            anchor="ma",
        )

    draw.text(
        (CANVAS_W - MARGIN, CANVAS_H - 32),
        "devBot · Save the World",
        font=font_small,
        fill=(150, 160, 178, 255),
        anchor="rs",
    )

    buffer = io.BytesIO()
    canvas.convert("RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _to_rgb(color: int) -> tuple[int, int, int]:
    return ((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)

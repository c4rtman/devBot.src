"""Bartender: colour extraction from the bot avatar, banner processing, image helpers."""

from __future__ import annotations

import colorsys
import io
import logging
from colorsys import rgb_to_hsv

from PIL import Image

log = logging.getLogger(__name__)

DEFAULT_THEME_COLOR = 0xEAD7A7


def hex_to_int(value: str | int) -> int:
    if isinstance(value, int):
        return value & 0xFFFFFF
    text = str(value).strip().lstrip("#").strip()
    try:
        return int(text, 16) & 0xFFFFFF
    except ValueError:
        return DEFAULT_THEME_COLOR


def int_to_hex(value: int) -> str:
    return f"#{value & 0xFFFFFF:06X}"


def _normalise_for_embed(red: int, green: int, blue: int) -> int:
    """Keep an accent colour vivid enough to read on Discord's dark theme."""
    h, s, v = rgb_to_hsv(red / 255, green / 255, blue / 255)
    s = min(0.85, max(s, 0.28))
    v = min(0.92, max(v, 0.72))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


def extract_theme_color(image_bytes: bytes) -> int:
    """Pick a readable accent colour from an image (the bot's profile picture)."""
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((96, 96))
    except Exception as exc:
        log.debug("Theme colour extraction failed: %s", exc)
        return DEFAULT_THEME_COLOR

    quantized = image.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    total = sum(count for count, _ in counts) or 1

    candidates: list[tuple[float, int, int, int]] = []
    for count, index in counts:
        base = index * 3
        if base + 2 >= len(palette):
            continue
        red, green, blue = palette[base], palette[base + 1], palette[base + 2]
        _, sat, val = rgb_to_hsv(red / 255, green / 255, blue / 255)
        if val < 0.28 or val > 0.985 or sat < 0.07:
            continue  # near-black, blown-out white, or grey: not an accent
        share = count / total
        if share < 0.015:
            continue
        candidates.append((share * (0.35 + sat) * val, red, green, blue))

    if not candidates:
        return DEFAULT_THEME_COLOR
    candidates.sort(reverse=True)
    _, red, green, blue = candidates[0]
    return _normalise_for_embed(red, green, blue)


def strip_dark_background(image_bytes: bytes, threshold: int = 42) -> bytes:
    """Make near-black pixels transparent (used for Epic banner icons)."""
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    except Exception:
        return image_bytes
    pixels = image.load()
    width, height = image.size
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if r + g + b <= threshold * 3:
                pixels[x, y] = (r, g, b, 0)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()

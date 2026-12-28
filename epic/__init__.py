"""Epic Games API layer."""

from .client import EpicClient
from .endpoints import ENDPOINTS, EpicEndpoints, EpicGamesServices
from .errors import EpicGamesAPIError
from .profiles import (
    FortniteProfile,
    McpOperation,
    first_profile,
    format_utc,
    item_attributes,
    iter_items,
    parse_utc,
    seconds_from_now,
    stats_attributes,
    utc_now,
)

__all__ = [
    "ENDPOINTS",
    "EpicClient",
    "EpicEndpoints",
    "EpicGamesAPIError",
    "EpicGamesServices",
    "FortniteProfile",
    "McpOperation",
    "first_profile",
    "format_utc",
    "item_attributes",
    "iter_items",
    "parse_utc",
    "seconds_from_now",
    "stats_attributes",
    "utc_now",
]

"""Epic Games service URLs and endpoint builders."""

from __future__ import annotations

from dataclasses import dataclass


class EpicGamesServices:
    ACCOUNT = "https://account-public-service-prod03.ol.epicgames.com"
    AVATAR = "https://avatar-service-prod.identity.live.on.epicgames.com"
    CALDERA = "https://caldera-service-prod.ecosec.on.epicgames.com"
    DISCOVERY = "https://fn-service-discovery-live-public.ogs.live.on.epicgames.com"
    FRIENDS = "https://friends-public-service-prod.ol.epicgames.com"
    FORTNITE = "https://fortnite-public-service-prod11.ol.epicgames.com"
    LIGHTSWITCH = "https://lightswitch-public-service-prod06.ol.epicgames.com"
    LINKS = "https://links-public-service-live.ol.epicgames.com"
    PARTY = "https://party-service-prod.ol.epicgames.com"
    STATS = "https://statsproxy-public-service-live.ol.epicgames.com"
    USER_SEARCH = "https://user-search-service-prod.ol.epicgames.com"
    WORLD_INFO = "https://fngw-mcp-gc-livefn.ol.epicgames.com"


@dataclass(frozen=True, slots=True)
class EpicEndpoints:
    # OAuth
    oauth_token: str = EpicGamesServices.ACCOUNT + "/account/api/oauth/token"
    oauth_exchange: str = EpicGamesServices.ACCOUNT + "/account/api/oauth/exchange"
    oauth_verify: str = EpicGamesServices.ACCOUNT + "/account/api/oauth/verify"
    oauth_device_auth: str = EpicGamesServices.ACCOUNT + "/account/api/public/account"
    # Account
    account_avatars: str = EpicGamesServices.AVATAR + "/v1/avatar/fortnite/ids"
    account_display_name: str = EpicGamesServices.ACCOUNT + "/account/api/public/account/displayName"
    account_email: str = EpicGamesServices.ACCOUNT + "/account/api/public/account/email"
    account_by_id: str = EpicGamesServices.ACCOUNT + "/account/api/public/account"
    accounts_by_id: str = EpicGamesServices.ACCOUNT + "/account/api/public/account"
    user_search: str = EpicGamesServices.USER_SEARCH + "/api/v1/search"
    # Caldera
    caldera: str = EpicGamesServices.CALDERA + "/caldera/api/v1/launcher/racp"
    # Fortnite
    fortnite_status: str = EpicGamesServices.LIGHTSWITCH + "/lightswitch/api/service/bulk/status?serviceId=Fortnite"
    catalog: str = EpicGamesServices.FORTNITE + "/fortnite/api/storefront/v2/catalog"
    timeline: str = EpicGamesServices.FORTNITE + "/fortnite/api/calendar/v1/timeline"
    mcp: str = EpicGamesServices.FORTNITE + "/fortnite/api/game/v2/profile"
    world_info: str = EpicGamesServices.WORLD_INFO + "/fortnite/api/game/v2/world/info"
    party: str = EpicGamesServices.PARTY + "/party/api/v1/Fortnite"
    discovery: str = EpicGamesServices.DISCOVERY + "/api/v1"
    mnemonic: str = EpicGamesServices.LINKS + "/links/api/fn/mnemonic"
    # Battle Royale
    br_stats: str = EpicGamesServices.STATS + "/statsproxy/api/statsv2"
    br_inventory: str = EpicGamesServices.FORTNITE + "/fortnite/api/game/v2/br-inventory/account"
    # Friends
    friends: str = EpicGamesServices.FRIENDS + "/friends/api/v1"
    friends_block: str = EpicGamesServices.FRIENDS + "/friends/api/public/blocklist"


ENDPOINTS = EpicEndpoints()

# Fortnite-API.com (community data: cosmetics, playlists).
FORTNITE_API_BASE = "https://fortnite-api.com"
COSMETIC_ICON_URL = "https://fortnite-api.com/images/cosmetics/br/{cosmetic_id}/icon.png"
BANNER_ICON_URL = "https://fortnite-api.com/images/banners/{banner_id}/smallicon.png"

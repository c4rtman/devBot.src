"""Fortnite profile / MCP operation names plus small typed accessors."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from ..errors import ProfileUnavailableError


class FortniteProfile(str, Enum):
    ATHENA = "athena"
    COMMON_CORE = "common_core"
    CAMPAIGN = "campaign"
    THEATER0 = "theater0"
    THEATER1 = "theater1"
    THEATER2 = "theater2"
    OUTPOST0 = "outpost0"
    COLLECTIONS = "collections"
    COLLECTION_BOOK_PEOPLE0 = "collection_book_people0"
    COLLECTION_BOOK_SCHEMATICS0 = "collection_book_schematics0"
    METADATA = "metadata"
    COMMON_PUBLIC = "common_public"
    CREATIVE = "creative"
    RECYCLE_BIN = "recycle_bin"


class McpOperation(str, Enum):
    QUERY_PUBLIC_PROFILE = "QueryPublicProfile"
    QUERY_PROFILE = "QueryProfile"
    CLAIM_LOGIN_REWARD = "ClaimLoginReward"
    CLIENT_QUEST_LOGIN = "ClientQuestLogin"
    POPULATE_PREROLLED_OFFERS = "PopulatePrerolledOffers"
    PURCHASE_CATALOG_ENTRY = "PurchaseCatalogEntry"
    FORT_REROLL_DAILY_QUEST = "FortRerollDailyQuest"
    SET_MTX_PLATFORM = "SetMtxPlatform"
    RECYCLE_ITEM_BATCH = "RecycleItemBatch"
    RECYCLE_ITEM = "RecycleItem"
    REFRESH_EXPEDITIONS = "RefreshExpeditions"
    PURCHASE_HOMEBASE_NODE = "PurchaseHomebaseNode"
    OPEN_CARD_PACK_BATCH = "OpenCardPackBatch"
    OPEN_CARD_PACK = "OpenCardPack"
    UNSLOT_ALL_WORKERS = "UnslotAllWorkers"
    UNASSIGN_ALL_SQUADS = "UnassignAllSquads"
    TRANSMOG_ITEM = "TransmogItem"
    SKIP_TUTORIAL = "SkipTutorial"
    MODIFY_MISSION = "ModifyMission"
    ISSUE_FRIEND_CODE = "IssueFriendCode"
    INCREMENT_NAMED_COUNTER_STAT = "IncrementNamedCounterStat"
    GET_MCP_TIME_FOR_LOGIN = "GetMcpTimeForLogin"
    EQUIP_CHAR_COSMETIC = "EquipCharCosmetic"
    END_PRIMARY_MISSION = "EndPrimaryMission"
    EARN_SCORE = "EarnScore"
    CONVERT_ITEM = "ConvertItem"
    CONSUME_ITEMS = "ConsumeItems"
    COLLECT_EXPEDITION = "CollectExpedition"
    CLAIM_MISSION_ALERT_REWARDS = "ClaimMissionAlertRewards"
    CLAIM_COLLECTION_BOOK_REWARDS = "ClaimCollectionBookRewards"
    CLAIM_COLLECTED_RESOURCES = "ClaimCollectedResources"
    ASSIGN_WORKER_TO_SQUAD_BATCH = "AssignWorkerToSquadBatch"
    ASSIGN_WORKER_TO_SQUAD = "AssignWorkerToSquad"
    APPLY_ALTERATION = "ApplyAlteration"
    ACTIVATE_CONSUMABLE = "ActivateConsumable"
    SET_AFFILIATE_NAME = "SetAffiliateName"
    CLAIM_MFA_ENABLED = "ClaimMfaEnabled"
    SET_LOADOUT_NAME = "SetLoadoutName"
    SET_ACTIVE_HERO_LOADOUT = "SetActiveHeroLoadout"
    SET_HOMEBASE_NAME = "SetHomebaseName"
    PURCHASE_OR_UPGRADE_HOMEBASE_NODE = "PurchaseOrUpgradeHomebaseNode"
    ABANDON_EXPEDITION = "AbandonExpedition"
    UPDATE_OUTPOST_CORE = "UpdateOutpostCore"
    UPDATE_DEPLOYABLE_BASE_TIER_PROGRESSION = "UpdateDeployableBaseTierProgression"
    CREATE_OR_UPGRADE_OUTPOST_ITEM = "CreateOrUpgradeOutpostItem"
    CREATE_DEPLOYABLE_BASE_ITEM = "CreateDeployableBaseItem"
    UPGRADE_SLOTTED_ITEM = "UpgradeSlottedItem"
    CONVERT_SLOTTED_ITEM = "ConvertSlottedItem"
    CLAIM_COLLECTION_BOOK_PAGE_REWARDS = "ClaimCollectionBookPageRewards"
    SET_BATTLE_ROYALE_BANNER = "SetBattleRoyaleBanner"
    END_BATTLE_ROYALE_GAME = "EndBattleRoyaleGame"
    EQUIP_BATTLE_ROYALE_CUSTOMIZATION = "EquipBattleRoyaleCustomization"
    UPDATE_BUILDING_LEVEL_AND_RATING = "UpdateBuildingLevelAndRating"
    UNLOAD_WAREHOUSE = "UnloadWarehouse"
    DESTROY_WORLD_ITEMS = "DestroyWorldItems"
    STORAGE_TRANSFER = "StorageTransfer"
    PURCHASE_RESEARCH_STAT_UPGRADE = "PurchaseResearchStatUpgrade"
    CLAIM_DIFFICULTY_INCREASE_REWARDS = "ClaimDifficultyIncreaseRewards"
    SET_ITEM_ARCHIVED_STATUS_BATCH = "SetItemArchivedStatusBatch"
    MODIFY_QUICKBAR = "ModifyQuickbar"
    LOCK_PROFILE_FOR_WRITE = "LockProfileForWrite"
    UNLOCK_PROFILE_FOR_WRITE = "UnlockProfileForWrite"


def first_profile(mcp_response: Any) -> dict[str, Any]:
    """Return ``profileChanges[0].profile`` or raise :class:`ProfileUnavailableError`."""
    if not isinstance(mcp_response, dict):
        raise ProfileUnavailableError()
    changes = mcp_response.get("profileChanges")
    if not isinstance(changes, list) or not changes:
        raise ProfileUnavailableError()
    profile = changes[0].get("profile")
    if not isinstance(profile, dict):
        raise ProfileUnavailableError()
    return profile


def iter_items(profile: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ``(item_id, item)`` for every inventory entry of a profile."""
    items = profile.get("items")
    if not isinstance(items, dict):
        return
    for item_id, item in items.items():
        if isinstance(item, dict):
            yield item_id, item


def stats_attributes(profile: dict[str, Any]) -> dict[str, Any]:
    stats = profile.get("stats")
    if not isinstance(stats, dict):
        return {}
    attributes = stats.get("attributes")
    return attributes if isinstance(attributes, dict) else {}


def item_attributes(item: dict[str, Any]) -> dict[str, Any]:
    attributes = item.get("attributes")
    return attributes if isinstance(attributes, dict) else {}


def parse_utc(value: Any) -> datetime | None:
    """Parse the ISO-8601 timestamps Epic returns (with or without ``Z``)."""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        # Epic occasionally returns trailing fractional seconds beyond microseconds.
        try:
            parsed = datetime.fromisoformat(text[:26] + "+00:00")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc(value: datetime | None) -> str:
    if value is None:
        return "Never"
    return value.strftime("%Y-%m-%d %H:%M:%S UTC")


def seconds_from_now(value: datetime | None, *, now: datetime | None = None) -> int:
    if value is None:
        return 0
    delta = value - (now or utc_now())
    if delta <= timedelta(0):
        return 0
    return int(delta.total_seconds())

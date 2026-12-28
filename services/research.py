"""Save the World research: point collection, stat upgrades, the 30-minute auto-research loop."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..epic import EpicClient, EpicGamesAPIError, first_profile, item_attributes, iter_items, stats_attributes
from ..errors import BotError
from .auth import BearerAuth

log = logging.getLogger(__name__)

STATS: tuple[str, ...] = ("fortitude", "offense", "resistance", "technology")
STAT_LABELS: dict[str, str] = {
    "fortitude": "Fortitude",
    "offense": "Offense",
    "resistance": "Resistance",
    "technology": "Technology",
}
MAX_RESEARCH_LEVEL = 120
POINT_CAP_PER_DAY = 368_000
COLLECTOR_TEMPLATE = "CollectedResource:Token_collectionresource_nodegatetoken01"
RESEARCH_TOKEN_TEMPLATE = "Token:collectionresource_nodegatetoken01"

# (lifetime level threshold, upgrade cost). Epic's step curve.
RESEARCH_CHART: tuple[tuple[float, float], ...] = (
    (0.0, 0.0),
    (1.0, 300.0),
    (10.0, 300.0),
    (11.0, 600.0),
    (20.0, 600.0),
    (21.0, 900.0),
    (30.0, 900.0),
    (31.0, 1200.0),
    (40.0, 1200.0),
    (41.0, 1500.0),
    (50.0, 1500.0),
    (51.0, 1800.0),
    (60.0, 1800.0),
    (61.0, 2400.0),
    (70.0, 2400.0),
    (71.0, 3000.0),
    (80.0, 3000.0),
    (81.0, 3600.0),
    (90.0, 3600.0),
    (91.0, 4200.0),
    (120.0, 4200.0),
)


def research_cost(level: int) -> float:
    """Research points needed to go from ``level`` to ``level + 1``."""
    cost = 0.0
    target = level + 1
    for threshold, value in RESEARCH_CHART:
        if threshold <= target:
            cost = value
        else:
            break
    return cost


@dataclass(slots=True)
class ResearchStep:
    stat: str
    level: int
    cost: float
    points: int
    upgraded: bool
    note: str = ""

    @property
    def label(self) -> str:
        return STAT_LABELS.get(self.stat, self.stat.title())


@dataclass(slots=True)
class ResearchReport:
    display_name: str
    points_before: int = 0
    points_after: int = 0
    collectors_claimed: int = 0
    steps: list[ResearchStep] = field(default_factory=list)

    @property
    def upgrades(self) -> int:
        return sum(1 for step in self.steps if step.upgraded)


class ResearchService:
    def __init__(self, epic: EpicClient) -> None:
        self._epic = epic

    async def _campaign_profile(self, bearer: BearerAuth) -> dict[str, Any]:
        response = await self._epic.compose_mcp(
            bearer.access_token, bearer.account_id, "campaign", "QueryPublicProfile"
        )
        return first_profile(response)

    @staticmethod
    def _points(profile: dict[str, Any]) -> int:
        total = 0.0
        for _, item in iter_items(profile):
            if item.get("templateId") == RESEARCH_TOKEN_TEMPLATE:
                total += float(item.get("quantity") or 0)
        return int(total)

    @staticmethod
    def _levels(profile: dict[str, Any]) -> dict[str, int]:
        levels = stats_attributes(profile).get("research_levels")
        result = {stat: 0 for stat in STATS}
        if isinstance(levels, dict):
            for stat in STATS:
                try:
                    result[stat] = int(levels.get(stat) or 0)
                except (TypeError, ValueError):
                    result[stat] = 0
        return result

    async def collect_points(self, bearer: BearerAuth) -> tuple[int, int]:
        """Claim all ready research collectors. Returns ``(points, collectors_claimed)``."""
        profile = await self._campaign_profile(bearer)
        collectors = [
            item_id
            for item_id, item in iter_items(profile)
            if item.get("templateId") == COLLECTOR_TEMPLATE
        ]
        if collectors:
            await self._epic.compose_mcp(
                bearer.access_token,
                bearer.account_id,
                "campaign",
                "ClaimCollectedResources",
                {"collectorsToClaim": collectors},
            )
            profile = await self._campaign_profile(bearer)
        return self._points(profile), len(collectors)

    async def _purchase(self, bearer: BearerAuth, stat: str) -> None:
        payload = {"statId": stat}
        try:
            await self._epic.compose_mcp(
                bearer.access_token, bearer.account_id, "campaign", "PurchaseResearchStatUpgrade", payload
            )
        except EpicGamesAPIError as exc:
            # Some MCP gateways expect the capitalised stat name; retry once.
            if exc.code == "errors.com.epicgames.validation.validation_failed":
                await self._epic.compose_mcp(
                    bearer.access_token,
                    bearer.account_id,
                    "campaign",
                    "PurchaseResearchStatUpgrade",
                    {"statId": stat.capitalize()},
                )
                return
            raise

    async def upgrade_stat(self, bearer: BearerAuth, stat: str) -> ResearchStep:
        stat = stat.lower()
        if stat not in STATS:
            raise BotError(f"Unknown research stat **{stat}**. Pick fortitude, offense, resistance or technology.")
        profile = await self._campaign_profile(bearer)
        points = self._points(profile)
        level = self._levels(profile)[stat]
        if level >= MAX_RESEARCH_LEVEL:
            raise BotError(f"**{STAT_LABELS[stat]}** is already at the maximum level ({MAX_RESEARCH_LEVEL}).")
        cost = research_cost(level)
        if points < cost:
            raise BotError(
                f"Not enough research points to upgrade **{STAT_LABELS[stat]}** "
                f"({points:,} / {int(cost):,})."
            )
        await self._purchase(bearer, stat)
        return ResearchStep(stat=stat, level=level, cost=cost, points=points, upgraded=True)

    async def run_auto(self, bearer: BearerAuth) -> ResearchReport:
        """Collect points, then spend them on the cheapest stat first until dry."""
        report = ResearchReport(display_name=bearer.display_name)
        report.points_before, report.collectors_claimed = await self.collect_points(bearer)

        profile = await self._campaign_profile(bearer)
        levels = self._levels(profile)
        order = sorted(STATS, key=lambda name: (levels[name], name))

        for stat in order:
            profile = await self._campaign_profile(bearer)
            points = self._points(profile)
            level = self._levels(profile)[stat]
            if level >= MAX_RESEARCH_LEVEL:
                continue
            cost = research_cost(level)
            if points >= cost:
                try:
                    await self._purchase(bearer, stat)
                except EpicGamesAPIError as exc:
                    report.steps.append(
                        ResearchStep(stat, level, cost, points, False, note=exc.friendly[1])
                    )
                    continue
                report.steps.append(ResearchStep(stat, level, cost, points, True))
            else:
                report.steps.append(ResearchStep(stat, level, cost, points, False, note="Saving up"))

        profile = await self._campaign_profile(bearer)
        report.points_after = self._points(profile)
        return report

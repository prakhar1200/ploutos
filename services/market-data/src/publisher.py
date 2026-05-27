"""Publishes MarketSnapshotEvent to the event bus."""

from __future__ import annotations

import logging

from ploutos_core.events.bus import EventBus, EventBusAdapter
from ploutos_core.events.schemas import MarketFeatures, MarketSnapshotEvent, STREAM_MARKET_SNAPSHOT
from .adapters.polygon import RawBar

log = logging.getLogger(__name__)


class SnapshotPublisher:
    def __init__(self, bus: EventBusAdapter) -> None:
        self._bus = bus

    @classmethod
    def from_env(cls) -> "SnapshotPublisher":
        return cls(bus=EventBus.from_env())

    async def publish(self, bar: RawBar, features: MarketFeatures) -> None:
        event = MarketSnapshotEvent(
            source   = "market-data-service",
            symbol   = bar.symbol,
            price    = bar.close,
            open     = bar.open,
            high     = bar.high,
            low      = bar.low,
            volume   = bar.volume,
            features = features,
        )
        await self._bus.publish(STREAM_MARKET_SNAPSHOT, event.model_dump_json())
        log.debug("published snapshot price=%.2f rsi=%s", bar.close, features.rsi_14)

    async def close(self) -> None:
        await self._bus.close()

"""
market-data-service
-------------------
Connects to Polygon.io WebSocket, computes technical features,
and publishes MarketSnapshotEvent to the event bus every poll interval.

Owner: Data team
Publishes: market.snapshot
"""

import asyncio
import logging
import os
import signal

from .adapters.polygon import PolygonAdapter
from .feature_engine import FeatureEngine
from .publisher import SnapshotPublisher

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
log = logging.getLogger("market-data")


async def main() -> None:
    log.info("Ploutos market-data-service starting")

    adapter     = PolygonAdapter.from_env()
    engine      = FeatureEngine()
    publisher   = SnapshotPublisher.from_env()

    stop_event = asyncio.Event()

    def _handle_shutdown(*_):
        log.info("shutdown signal received")
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT,  _handle_shutdown)

    async with adapter:
        log.info("connected to Polygon — streaming SPX")
        async for raw_bar in adapter.stream(stop_event):
            features = engine.compute(raw_bar)
            await publisher.publish(raw_bar, features)

    await publisher.close()
    log.info("market-data-service stopped")


if __name__ == "__main__":
    asyncio.run(main())

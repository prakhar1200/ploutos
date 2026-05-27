"""
EventBus — pluggable publish/subscribe transport.

Local:  Redis Streams  (EVENT_BUS_DRIVER=redis)
Cloud:  Azure Service Bus  (EVENT_BUS_DRIVER=azure-service-bus)

Usage:
    bus = EventBus.from_env()
    await bus.publish(STREAM_AGENT_SIGNAL, event.model_dump_json())

    async for msg in bus.subscribe(STREAM_MARKET_SNAPSHOT, group="agent"):
        snapshot = MarketSnapshotEvent.model_validate_json(msg)
"""

from __future__ import annotations

import json
import logging
import os
from abc import ABC, abstractmethod
from typing import AsyncIterator

log = logging.getLogger(__name__)


class EventBusAdapter(ABC):
    @abstractmethod
    async def publish(self, stream: str, payload: str) -> None: ...

    @abstractmethod
    async def subscribe(
        self, stream: str, group: str, consumer: str = "default"
    ) -> AsyncIterator[str]: ...

    @abstractmethod
    async def close(self) -> None: ...


# ─── Redis Streams ────────────────────────────────────────────────────────

class RedisEventBus(EventBusAdapter):
    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis
        self._redis = aioredis.from_url(url, decode_responses=True)

    async def publish(self, stream: str, payload: str) -> None:
        await self._redis.xadd(stream, {"data": payload})
        log.debug("published to %s", stream)

    async def subscribe(
        self, stream: str, group: str, consumer: str = "default"
    ) -> AsyncIterator[str]:
        # create consumer group if missing
        try:
            await self._redis.xgroup_create(stream, group, id="0", mkstream=True)
        except Exception:
            pass  # group already exists

        while True:
            results = await self._redis.xreadgroup(
                group, consumer, {stream: ">"}, count=10, block=1000
            )
            for _stream, messages in (results or []):
                for msg_id, fields in messages:
                    yield fields["data"]
                    await self._redis.xack(stream, group, msg_id)

    async def close(self) -> None:
        await self._redis.aclose()


# ─── Azure Service Bus (stub — implement when moving to AKS) ─────────────

class AzureServiceBusEventBus(EventBusAdapter):
    """
    Implement using azure-servicebus SDK.
    Replace RedisEventBus with this class when EVENT_BUS_DRIVER=azure-service-bus.
    The interface is identical — no changes needed in service code.
    """

    def __init__(self, connection_string: str) -> None:
        raise NotImplementedError(
            "AzureServiceBusEventBus is a scaffold. "
            "Implement with azure-servicebus SDK for AKS deployment."
        )

    async def publish(self, stream: str, payload: str) -> None: ...
    async def subscribe(self, stream: str, group: str, consumer: str = "default") -> AsyncIterator[str]: ...
    async def close(self) -> None: ...


# ─── Factory ──────────────────────────────────────────────────────────────

class EventBus:
    @staticmethod
    def from_env() -> EventBusAdapter:
        driver = os.getenv("EVENT_BUS_DRIVER", "redis")
        if driver == "redis":
            url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
            log.info("event bus: Redis Streams @ %s", url)
            return RedisEventBus(url)
        if driver == "azure-service-bus":
            conn = os.getenv("AZURE_SERVICE_BUS_CONNECTION_STRING", "")
            log.info("event bus: Azure Service Bus")
            return AzureServiceBusEventBus(conn)
        raise ValueError(f"Unknown EVENT_BUS_DRIVER: {driver}")

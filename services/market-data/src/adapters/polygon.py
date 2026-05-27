"""
DataSourceAdapter — pluggable market data interface.

Implement this ABC to add any data source (Tradier, Yahoo Finance, IEX, etc.)
without changing anything else in the pipeline.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import AsyncIterator

import websockets

log = logging.getLogger(__name__)


@dataclass
class RawBar:
    """Normalised OHLCV bar — output of any DataSourceAdapter."""
    symbol:    str
    timestamp: str
    open:      float
    high:      float
    low:       float
    close:     float
    volume:    int
    vwap:      float | None = None


class DataSourceAdapter(ABC):
    """
    Every data source must implement this interface.
    The rest of the pipeline only knows about RawBar — not about Polygon,
    Tradier, or any specific vendor.
    """

    @abstractmethod
    async def __aenter__(self) -> "DataSourceAdapter": ...

    @abstractmethod
    async def __aexit__(self, *args) -> None: ...

    @abstractmethod
    async def stream(self, stop: asyncio.Event) -> AsyncIterator[RawBar]:
        """Yield RawBar objects until stop is set."""
        ...


# ─── Polygon.io implementation ────────────────────────────────────────────

POLYGON_WS_URL = "wss://delayed.polygon.io/stocks"  # use wss://socket.polygon.io for real-time paid


class PolygonAdapter(DataSourceAdapter):
    """
    Streams real-time (or delayed) bars from Polygon.io WebSocket.

    Polygon sends aggregate bars on the "A." channel.
    Docs: https://polygon.io/docs/stocks/ws_stocks_a
    """

    def __init__(self, api_key: str, symbol: str = "SPX") -> None:
        self._api_key = api_key
        self._symbol  = symbol
        self._ws      = None

    @classmethod
    def from_env(cls) -> "PolygonAdapter":
        return cls(
            api_key=os.environ["POLYGON_API_KEY"],
            symbol=os.getenv("MARKET_SYMBOL", "SPX"),
        )

    async def __aenter__(self) -> "PolygonAdapter":
        self._ws = await websockets.connect(POLYGON_WS_URL)
        # authenticate
        await self._ws.send(json.dumps({"action": "auth", "params": self._api_key}))
        auth_resp = json.loads(await self._ws.recv())
        log.info("Polygon auth response: %s", auth_resp)

        # subscribe to second aggregates
        await self._ws.send(json.dumps({
            "action": "subscribe",
            "params": f"A.{self._symbol}"
        }))
        log.info("subscribed to A.%s", self._symbol)
        return self

    async def __aexit__(self, *args) -> None:
        if self._ws:
            await self._ws.close()

    async def stream(self, stop: asyncio.Event) -> AsyncIterator[RawBar]:
        while not stop.is_set():
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=5.0)
                messages = json.loads(raw)
                for msg in messages:
                    if msg.get("ev") == "A":  # aggregate bar
                        yield RawBar(
                            symbol    = msg["sym"],
                            timestamp = str(msg["s"]),   # start timestamp ms
                            open      = msg["o"],
                            high      = msg["h"],
                            low       = msg["l"],
                            close     = msg["c"],
                            volume    = msg["av"],        # accumulated volume
                            vwap      = msg.get("vw"),
                        )
            except asyncio.TimeoutError:
                continue
            except websockets.ConnectionClosed:
                log.warning("Polygon WebSocket closed — reconnecting")
                break

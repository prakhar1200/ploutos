"""
notification-service
--------------------
Subscribes to agent.signal events and delivers alerts via
the configured channel. Adding a new channel = one new class.

Owner: Notifications team
Subscribes: agent.signal
Channels:   telegram | webhook | none
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal as _signal
from abc import ABC, abstractmethod

import httpx

from ploutos_core.events.bus import EventBus, EventBusAdapter
from ploutos_core.events.schemas import AgentSignalEvent, STREAM_AGENT_SIGNAL

log = logging.getLogger(__name__)


# ─── NotificationChannel interface ────────────────────────────────────────

class NotificationChannel(ABC):
    @abstractmethod
    async def send(self, event: AgentSignalEvent) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...


# ─── Telegram ─────────────────────────────────────────────────────────────

class TelegramChannel(NotificationChannel):
    BASE = "https://api.telegram.org"

    def __init__(self, token: str, chat_id: str) -> None:
        self._token   = token
        self._chat_id = chat_id
        self._http    = httpx.AsyncClient(base_url=self.BASE, timeout=10.0)

    def _format(self, event: AgentSignalEvent) -> str:
        direction_emoji = {"BULLISH": "🟢", "BEARISH": "🔴", "NO_SETUP": "⚪"}.get(
            event.direction.value, "❓"
        )
        confidence_bar = "█" * int(event.confidence * 10) + "░" * (10 - int(event.confidence * 10))

        lines = [
            f"*Ploutos Signal* {direction_emoji}",
            f"Symbol: `{event.symbol}`",
            f"Direction: *{event.direction.value}*",
            f"Confidence: `{confidence_bar}` {event.confidence:.0%}",
            "",
            f"_{event.rationale}_",
        ]

        if event.suggested_trade:
            t = event.suggested_trade
            lines += [
                "",
                f"Suggested: `{t.get('option_type','').upper()} {t.get('strike')} {t.get('expiry')}`",
            ]

        lines += [
            "",
            f"RSI: `{event.features.rsi_14}`  VWAP Δ: `{event.features.price_vs_vwap}%`",
            f"Skill: `{event.skill_version}`",
        ]

        return "\n".join(lines)

    async def send(self, event: AgentSignalEvent) -> None:
        if event.direction.value == "NO_SETUP":
            return  # don't ping for NO_SETUP
        text = self._format(event)
        resp = await self._http.post(
            f"/bot{self._token}/sendMessage",
            json={"chat_id": self._chat_id, "text": text, "parse_mode": "Markdown"},
        )
        resp.raise_for_status()
        log.info("telegram alert sent for %s signal", event.direction.value)

    async def close(self) -> None:
        await self._http.aclose()


# ─── Webhook ──────────────────────────────────────────────────────────────

class WebhookChannel(NotificationChannel):
    def __init__(self, url: str) -> None:
        self._url  = url
        self._http = httpx.AsyncClient(timeout=10.0)

    async def send(self, event: AgentSignalEvent) -> None:
        payload = event.model_dump(mode="json")
        resp    = await self._http.post(self._url, json=payload)
        resp.raise_for_status()
        log.info("webhook delivered to %s", self._url)

    async def close(self) -> None:
        await self._http.aclose()


# ─── Null (no-op for dev) ─────────────────────────────────────────────────

class NullChannel(NotificationChannel):
    async def send(self, event: AgentSignalEvent) -> None:
        log.info(
            "[null channel] signal=%s confidence=%.2f rationale=%s",
            event.direction.value, event.confidence, event.rationale[:80],
        )

    async def close(self) -> None:
        pass


# ─── Factory ──────────────────────────────────────────────────────────────

def build_channel() -> NotificationChannel:
    ch = os.getenv("NOTIFICATION_CHANNEL", "none").lower()
    if ch == "telegram":
        return TelegramChannel(
            token   = os.environ["TELEGRAM_BOT_TOKEN"],
            chat_id = os.environ["TELEGRAM_CHAT_ID"],
        )
    if ch == "webhook":
        return WebhookChannel(url=os.environ["WEBHOOK_URL"])
    log.info("notification channel: none (set NOTIFICATION_CHANNEL to enable)")
    return NullChannel()


# ─── Service loop ─────────────────────────────────────────────────────────

class NotificationService:
    def __init__(self, bus: EventBusAdapter, channel: NotificationChannel) -> None:
        self._bus     = bus
        self._channel = channel

    @classmethod
    def from_env(cls) -> "NotificationService":
        return cls(bus=EventBus.from_env(), channel=build_channel())

    async def run(self, stop: asyncio.Event) -> None:
        log.info("notification-service listening on %s", STREAM_AGENT_SIGNAL)
        async for raw in self._bus.subscribe(
            STREAM_AGENT_SIGNAL, group="notification", consumer="primary"
        ):
            if stop.is_set():
                break
            try:
                event = AgentSignalEvent.model_validate_json(raw)
                await self._channel.send(event)
            except Exception as exc:
                log.exception("notification failed: %s", exc)

    async def close(self) -> None:
        await self._bus.close()
        await self._channel.close()


# ─── Entrypoint ───────────────────────────────────────────────────────────

async def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    )
    log.info("Ploutos notification-service starting")

    svc        = NotificationService.from_env()
    stop_event = asyncio.Event()

    def _handle_shutdown(*_):
        stop_event.set()

    _signal.signal(_signal.SIGTERM, _handle_shutdown)
    _signal.signal(_signal.SIGINT,  _handle_shutdown)

    await svc.run(stop_event)
    await svc.close()
    log.info("notification-service stopped")


if __name__ == "__main__":
    asyncio.run(main())

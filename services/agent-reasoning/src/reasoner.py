"""
AgentReasoner
-------------
Subscribes to market.snapshot events, runs the strategy skill pre-filter,
calls the Claude API for directional reasoning, and publishes agent.signal.

Every reasoning call is written to the reasoning_log via the observability
service REST API for post-market analysis.

Owner: Agent team
Subscribes: market.snapshot
Publishes:  agent.signal
Writes:     reasoning_log (via observability REST)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os

import anthropic
import httpx

from ploutos_core.events.bus import EventBus, EventBusAdapter
from ploutos_core.events.schemas import (
    AgentSignalEvent,
    MarketSnapshotEvent,
    SignalDirection,
    STREAM_AGENT_SIGNAL,
    STREAM_MARKET_SNAPSHOT,
)
from .skills.base import StrategySkill, load_skill

log = logging.getLogger(__name__)

OBSERVABILITY_URL = os.getenv("OBSERVABILITY_URL", "http://observability:8000")


class AgentReasoner:
    def __init__(
        self,
        bus:    EventBusAdapter,
        skill:  StrategySkill,
        client: anthropic.AsyncAnthropic,
        model:  str,
    ) -> None:
        self._bus    = bus
        self._skill  = skill
        self._client = client
        self._model  = model
        self._http   = httpx.AsyncClient(base_url=OBSERVABILITY_URL, timeout=5.0)

    @classmethod
    def from_env(cls) -> "AgentReasoner":
        return cls(
            bus    = EventBus.from_env(),
            skill  = load_skill(),
            client = anthropic.AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"]),
            model  = os.getenv("AGENT_MODEL", "claude-sonnet-4-6"),
        )

    # ── Main loop ─────────────────────────────────────────────────────────

    async def run(self, stop: asyncio.Event) -> None:
        log.info("agent-reasoning-service listening on %s", STREAM_MARKET_SNAPSHOT)
        async for raw in self._bus.subscribe(
            STREAM_MARKET_SNAPSHOT, group="agent-reasoning", consumer="primary"
        ):
            if stop.is_set():
                break
            try:
                snapshot = MarketSnapshotEvent.model_validate_json(raw)
                await self._process(snapshot)
            except Exception as exc:
                log.exception("error processing snapshot: %s", exc)

    # ── Processing ────────────────────────────────────────────────────────

    async def _process(self, snapshot: MarketSnapshotEvent) -> None:
        # fast pre-filter — no LLM call if conditions aren't met
        if not self._skill.pre_filter(snapshot):
            log.debug("snapshot filtered out by skill pre_filter")
            return

        log.info(
            "reasoning on SPX %.2f  RSI=%.1f  vol_ratio=%s",
            snapshot.price,
            snapshot.features.rsi_14,
            snapshot.features.volume_ratio,
        )

        user_content = self._build_user_message(snapshot)
        raw_response = await self._call_llm(user_content)

        if raw_response is None:
            return

        parsed = self._parse_response(raw_response)
        if parsed is None:
            return

        direction  = SignalDirection(parsed["direction"])
        confidence = float(parsed.get("confidence", 0.0))
        rationale  = parsed.get("rationale", "")

        signal = AgentSignalEvent(
            source          = "agent-reasoning-service",
            snapshot_id     = snapshot.event_id,
            symbol          = snapshot.symbol,
            direction       = direction,
            confidence      = confidence,
            rationale       = rationale,
            suggested_trade = self._skill.suggested_trade(snapshot, direction.value),
            skill_version   = self._skill.version,
            features        = snapshot.features,
        )

        await self._bus.publish(STREAM_AGENT_SIGNAL, signal.model_dump_json())
        log.info(
            "signal published: %s confidence=%.2f", direction.value, confidence
        )

        await self._log_reasoning(snapshot, signal, raw_response)

    # ── LLM call ──────────────────────────────────────────────────────────

    def _build_user_message(self, snapshot: MarketSnapshotEvent) -> str:
        return json.dumps({
            "symbol":        snapshot.symbol,
            "price":         snapshot.price,
            "open":          snapshot.open,
            "high":          snapshot.high,
            "low":           snapshot.low,
            "volume":        snapshot.volume,
            "rsi_14":        snapshot.features.rsi_14,
            "vwap":          snapshot.features.vwap,
            "volume_ratio":  snapshot.features.volume_ratio,
            "price_vs_vwap": snapshot.features.price_vs_vwap,
            "timestamp":     snapshot.timestamp.isoformat(),
        }, indent=2)

    async def _call_llm(self, user_content: str) -> str | None:
        try:
            response = await self._client.messages.create(
                model      = self._model,
                max_tokens = 1024,
                system     = self._skill.system_prompt(),
                messages   = [{"role": "user", "content": user_content}],
            )
            return response.content[0].text
        except Exception as exc:
            log.error("LLM call failed: %s", exc)
            return None

    def _parse_response(self, text: str) -> dict | None:
        try:
            # strip markdown fences if model wraps in ```json
            clean = text.strip().removeprefix("```json").removesuffix("```").strip()
            return json.loads(clean)
        except json.JSONDecodeError as exc:
            log.error("failed to parse LLM response as JSON: %s\n%s", exc, text)
            return None

    # ── Observability write ───────────────────────────────────────────────

    async def _log_reasoning(
        self,
        snapshot: MarketSnapshotEvent,
        signal:   AgentSignalEvent,
        raw_llm:  str,
    ) -> None:
        payload = {
            "event_id":      signal.event_id,
            "snapshot_id":   snapshot.event_id,
            "timestamp":     signal.timestamp.isoformat(),
            "signal":        signal.direction.value,
            "confidence":    signal.confidence,
            "rationale":     signal.rationale,
            "raw_llm":       raw_llm,
            "features":      signal.features.model_dump(),
            "skill_version": signal.skill_version,
        }
        try:
            resp = await self._http.post("/internal/reasoning-log", json=payload)
            resp.raise_for_status()
        except Exception as exc:
            log.warning("failed to write reasoning log: %s", exc)

    async def close(self) -> None:
        await self._bus.close()
        await self._http.aclose()

"""
StrategySkill — pluggable trading logic interface.

Each skill encapsulates:
  1. A system prompt that tells the LLM what to look for
  2. Pre-filter rules (fast, no LLM) that gate whether reasoning runs at all
  3. Post-signal rules for suggested trade construction

To add a new skill:
  - Create a new file in this directory
  - Subclass StrategySkill
  - Set STRATEGY_SKILL=your_skill_name in .env

Owner: Agent team
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from importlib import import_module

from ploutos_core.events.schemas import MarketFeatures, MarketSnapshotEvent

log = logging.getLogger(__name__)


class StrategySkill(ABC):
    version: str = "0.0.0"
    name:    str = "base"

    @abstractmethod
    def system_prompt(self) -> str:
        """
        The LLM system prompt for this strategy.
        Should describe: what setups to look for, what to avoid,
        what a BULLISH / BEARISH / NO_SETUP call means in this context.
        """
        ...

    @abstractmethod
    def pre_filter(self, snapshot: MarketSnapshotEvent) -> bool:
        """
        Fast deterministic gate — runs BEFORE the LLM call.
        Return False to skip reasoning entirely (saves tokens + latency).
        Use for: time-of-day gates, minimum volume checks, etc.
        """
        ...

    def suggested_trade(self, snapshot: MarketSnapshotEvent, direction: str) -> dict | None:
        """
        Optional: construct a trade suggestion after the LLM signal.
        Override to add strike selection, expiry, sizing logic.
        """
        return None


# ─── SPX 0DTE Skill ───────────────────────────────────────────────────────

class SPX0DTESkill(StrategySkill):
    """
    0DTE (same-day expiry) SPX options strategy.

    Looks for high-probability directional setups using:
    - RSI divergence / extremes
    - VWAP relationship
    - Volume confirmation
    - Time-of-day context (avoids first 15 min, last 30 min)

    This is a starter skill — refine the system prompt as you paper-trade
    and add notes to the reasoning_log.
    """

    version = "0.1.0"
    name    = "spx_0dte"

    def system_prompt(self) -> str:
        return """
You are Ploutos, an expert 0DTE SPX options trading analyst.

Your job is to evaluate real-time market data and determine whether a
high-probability directional trade setup exists for same-day SPX options.

## What you receive
A JSON snapshot with: price, OHLCV, RSI(14), VWAP, volume ratio,
price vs VWAP %, and time context.

## Your output (strict JSON, no other text)
{
  "direction": "BULLISH" | "BEARISH" | "NO_SETUP",
  "confidence": 0.0-1.0,
  "rationale": "2-3 sentence explanation of your reasoning",
  "key_factors": ["factor1", "factor2"],
  "risks": ["risk1", "risk2"]
}

## Bullish setup criteria (look for confluence of 3+)
- RSI < 35 and turning up (oversold + momentum shift)
- Price reclaiming VWAP from below
- Volume ratio > 1.2 (above average participation)
- Higher low forming on recent bars
- Time between 10:00 and 14:30 ET (avoid open chop and end-of-day decay)

## Bearish setup criteria (look for confluence of 3+)
- RSI > 65 and rolling over (overbought + momentum shift)
- Price rejected at VWAP from above
- Volume ratio > 1.2
- Lower high forming
- Time between 10:00 and 14:30 ET

## Always say NO_SETUP when
- RSI is between 40-60 (no directional edge)
- Volume ratio < 0.8 (low participation, unreliable moves)
- Within 15 minutes of market open (9:30-9:45 ET)
- Within 30 minutes of market close (after 15:30 ET)
- Conflicting signals (e.g. oversold RSI but price far below VWAP with high volume)

## Confidence calibration
- 0.9+ : 4+ confluent factors, clean signal
- 0.7-0.9: 3 confluent factors, minor concern
- 0.5-0.7: 2 factors, notable uncertainty
- Below 0.5: say NO_SETUP instead

Be conservative. A missed trade is far cheaper than a wrong trade on 0DTE.
""".strip()

    def pre_filter(self, snapshot: MarketSnapshotEvent) -> bool:
        """Skip LLM call if basic conditions aren't met."""
        f = snapshot.features

        # need at least RSI to be computed (requires 14+ bars)
        if f.rsi_14 is None:
            log.debug("pre_filter: RSI not ready, skipping")
            return False

        # skip if volume data is missing
        if f.volume_ratio is None:
            log.debug("pre_filter: volume ratio not ready, skipping")
            return False

        log.debug("pre_filter: passed — RSI=%.1f vol_ratio=%s", f.rsi_14, f.volume_ratio)
        return True

    def suggested_trade(self, snapshot: MarketSnapshotEvent, direction: str) -> dict | None:
        """
        Basic ATM strike suggestion.
        TODO: add proper strike selection logic using options chain data.
        """
        if direction == "NO_SETUP":
            return None

        price = snapshot.price
        atm_strike = round(price / 5) * 5  # round to nearest $5

        return {
            "symbol":       "SPXW",
            "expiry":       "0DTE",
            "strike":       atm_strike,
            "option_type":  "call" if direction == "BULLISH" else "put",
            "quantity":     1,
            "note":         "Suggested ATM — verify with live options chain before placing",
        }


# ─── Skill loader ─────────────────────────────────────────────────────────

_REGISTRY: dict[str, type[StrategySkill]] = {
    "spx_0dte": SPX0DTESkill,
}


def load_skill(name: str | None = None) -> StrategySkill:
    skill_name = name or os.getenv("STRATEGY_SKILL", "spx_0dte")
    if skill_name not in _REGISTRY:
        raise ValueError(
            f"Unknown strategy skill: '{skill_name}'. "
            f"Available: {list(_REGISTRY.keys())}"
        )
    cls = _REGISTRY[skill_name]
    log.info("loaded strategy skill: %s v%s", cls.name, cls.version)
    return cls()

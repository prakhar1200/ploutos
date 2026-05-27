"""
Ploutos shared event schemas.
All inter-service events are defined here so every service
speaks the same contract. Change here → affects all consumers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ─── Event names (stream keys in Redis / topics in Azure SB) ──────────────

STREAM_MARKET_SNAPSHOT = "market.snapshot"
STREAM_AGENT_SIGNAL    = "agent.signal"
STREAM_TRADE_OPENED    = "trade.opened"
STREAM_TRADE_CLOSED    = "trade.closed"
STREAM_TRADE_STOPPED   = "trade.stopped"


# ─── Enums ────────────────────────────────────────────────────────────────

class SignalDirection(str, Enum):
    BULLISH  = "BULLISH"
    BEARISH  = "BEARISH"
    NO_SETUP = "NO_SETUP"


class ExecutionMode(str, Enum):
    ALERT = "alert"
    AUTO  = "auto"


class TradeOutcome(str, Enum):
    WIN     = "WIN"
    LOSS    = "LOSS"
    EXPIRED = "EXPIRED"
    OPEN    = "OPEN"


# ─── Base ─────────────────────────────────────────────────────────────────

class PlouEvent(BaseModel):
    event_id:  str      = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    source:    str      = "unknown"


# ─── market.snapshot ──────────────────────────────────────────────────────

class MarketFeatures(BaseModel):
    """Computed technical features attached to each snapshot."""
    rsi_14:          float | None = None
    vwap:            float | None = None
    iv_rank:         float | None = None   # 0-100
    delta_atm:       float | None = None
    gamma_atm:       float | None = None
    bid_ask_spread:  float | None = None
    volume_ratio:    float | None = None   # current vol / 20d avg
    price_vs_vwap:   float | None = None   # % above/below VWAP
    extra:           dict[str, Any] = Field(default_factory=dict)


class MarketSnapshotEvent(PlouEvent):
    """Published by market-data-service every poll interval."""
    symbol:   str           = "SPX"
    price:    float
    open:     float
    high:     float
    low:      float
    volume:   int
    features: MarketFeatures


# ─── agent.signal ─────────────────────────────────────────────────────────

class AgentSignalEvent(PlouEvent):
    """Published by agent-reasoning-service after LLM evaluation."""
    snapshot_id:    str
    symbol:         str           = "SPX"
    direction:      SignalDirection
    confidence:     float         # 0.0 – 1.0
    rationale:      str           # full LLM reasoning text
    suggested_trade: dict[str, Any] | None = None  # e.g. strike, expiry, qty
    skill_version:  str           = "unknown"
    features:       MarketFeatures


# ─── trade events ─────────────────────────────────────────────────────────

class TradeOpenedEvent(PlouEvent):
    signal_id:   str
    symbol:      str
    order_id:    str
    direction:   SignalDirection
    strike:      float
    expiry:      str
    quantity:    int
    entry_price: float
    stop_price:  float
    target_price: float


class TradeClosedEvent(PlouEvent):
    order_id:    str
    exit_price:  float
    pnl_dollars: float
    outcome:     TradeOutcome
    reason:      str           # "target_hit" | "stop_hit" | "time_exit" | "manual"

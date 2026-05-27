"""
FeatureEngine
-------------
Stateful rolling-window indicator calculator.
Input:  RawBar
Output: MarketFeatures

Pure Python + numpy — no I/O, no network, easily unit-tested.
Add new indicators here without touching any other service.
"""

from __future__ import annotations

import logging
from collections import deque

import numpy as np

from ploutos_core.events.schemas import MarketFeatures
from .adapters.polygon import RawBar

log = logging.getLogger(__name__)

RSI_PERIOD    = 14
VOLUME_WINDOW = 20   # bars for average volume baseline


class FeatureEngine:
    def __init__(self) -> None:
        self._closes:  deque[float] = deque(maxlen=RSI_PERIOD + 1)
        self._volumes: deque[int]   = deque(maxlen=VOLUME_WINDOW)
        self._vwap_num: float = 0.0   # cumulative (price * volume)
        self._vwap_den: float = 0.0   # cumulative volume (resets each session)

    # ── Public ────────────────────────────────────────────────────────────

    def compute(self, bar: RawBar) -> MarketFeatures:
        self._closes.append(bar.close)
        self._volumes.append(bar.volume)
        self._update_vwap(bar)

        return MarketFeatures(
            rsi_14        = self._rsi(),
            vwap          = round(self._vwap(), 2) if self._vwap_den else None,
            volume_ratio  = self._volume_ratio(),
            price_vs_vwap = self._price_vs_vwap(bar.close),
            # iv_rank, delta, gamma populated by execution service (needs options chain)
        )

    def reset_session(self) -> None:
        """Call at market open to reset intraday accumulators."""
        self._vwap_num = 0.0
        self._vwap_den = 0.0
        log.info("FeatureEngine session reset")

    # ── Private ───────────────────────────────────────────────────────────

    def _rsi(self) -> float | None:
        if len(self._closes) < RSI_PERIOD + 1:
            return None
        closes = np.array(self._closes)
        deltas = np.diff(closes)
        gains  = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        avg_gain = gains[-RSI_PERIOD:].mean()
        avg_loss = losses[-RSI_PERIOD:].mean()
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return round(100 - (100 / (1 + rs)), 2)

    def _update_vwap(self, bar: RawBar) -> None:
        typical = (bar.high + bar.low + bar.close) / 3
        self._vwap_num += typical * bar.volume
        self._vwap_den += bar.volume

    def _vwap(self) -> float:
        return self._vwap_num / self._vwap_den if self._vwap_den else 0.0

    def _volume_ratio(self) -> float | None:
        if len(self._volumes) < 5:
            return None
        avg = np.mean(list(self._volumes)[:-1])
        return round(self._volumes[-1] / avg, 2) if avg else None

    def _price_vs_vwap(self, price: float) -> float | None:
        vwap = self._vwap()
        if not vwap:
            return None
        return round((price - vwap) / vwap * 100, 3)

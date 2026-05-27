"""
observability-service
---------------------
Owns the reasoning_log and trade_log tables.
Exposes REST endpoints for:
  - Internal writes (agent-reasoning, execution services)
  - External analytics queries (dashboard, post-market analysis)

Owner: Platform team
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

log = logging.getLogger(__name__)

DB_DSN = (
    f"postgresql://{os.getenv('POSTGRES_USER','ploutos')}:"
    f"{os.getenv('POSTGRES_PASSWORD','change_me')}@"
    f"{os.getenv('POSTGRES_HOST','postgres')}:"
    f"{os.getenv('POSTGRES_PORT','5432')}/"
    f"{os.getenv('POSTGRES_DB','ploutos')}"
)

_pool: asyncpg.Pool | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    _pool = await asyncpg.create_pool(DB_DSN, min_size=2, max_size=10)
    log.info("db pool ready")
    yield
    await _pool.close()


app = FastAPI(title="Ploutos Observability", lifespan=lifespan)


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialised")
    return _pool


# ─── Health ───────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "observability"}


# ─── Internal writes ──────────────────────────────────────────────────────

class ReasoningLogEntry(BaseModel):
    event_id:      str
    snapshot_id:   str | None = None
    timestamp:     str
    signal:        str
    confidence:    float
    rationale:     str
    raw_llm:       str | None = None
    features:      dict[str, Any] = {}
    skill_version: str = "unknown"
    model:         str | None = None


@app.post("/internal/reasoning-log", status_code=201)
async def write_reasoning_log(entry: ReasoningLogEntry):
    f = entry.features
    await pool().execute(
        """
        INSERT INTO reasoning_log
          (event_id, snapshot_id, ts, signal, confidence, rationale, raw_llm,
           features, price, rsi_14, vwap, volume_ratio, skill_version, model)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
        ON CONFLICT (event_id) DO NOTHING
        """,
        entry.event_id,
        entry.snapshot_id,
        entry.timestamp,
        entry.signal,
        entry.confidence,
        entry.rationale,
        entry.raw_llm,
        str(entry.features),
        f.get("price"),
        f.get("rsi_14"),
        f.get("vwap"),
        f.get("volume_ratio"),
        entry.skill_version,
        entry.model,
    )
    return {"status": "written"}


class TradeCloseUpdate(BaseModel):
    reasoning_event_id: str
    outcome:            str
    pnl_dollars:        float


@app.patch("/internal/reasoning-log/outcome")
async def update_outcome(update: TradeCloseUpdate):
    await pool().execute(
        """
        UPDATE reasoning_log
        SET outcome = $1, pnl_dollars = $2
        WHERE event_id = $3
        """,
        update.outcome,
        update.pnl_dollars,
        update.reasoning_event_id,
    )
    return {"status": "updated"}


# ─── Analytics API ────────────────────────────────────────────────────────

@app.get("/api/analysis/summary")
async def summary(date: str | None = None):
    """Daily P&L and win-rate summary."""
    rows = await pool().fetch("SELECT * FROM v_daily_summary LIMIT 30")
    return [dict(r) for r in rows]


@app.get("/api/analysis/win-loss")
async def win_loss_by_signal():
    """Win/loss breakdown by signal direction."""
    rows = await pool().fetch("SELECT * FROM v_win_loss_by_signal")
    return [dict(r) for r in rows]


@app.get("/api/analysis/reasoning-log")
async def get_reasoning_log(limit: int = 50, signal: str | None = None):
    """Recent reasoning log entries, optionally filtered by signal."""
    if signal:
        rows = await pool().fetch(
            "SELECT * FROM reasoning_log WHERE signal=$1 ORDER BY ts DESC LIMIT $2",
            signal.upper(), limit
        )
    else:
        rows = await pool().fetch(
            "SELECT * FROM reasoning_log ORDER BY ts DESC LIMIT $1", limit
        )
    return [dict(r) for r in rows]

# Ploutos 🏛️

> An extensible, event-driven AI trading agent for 0DTE SPX options — built for humans who want to stay in control.

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11+-brightgreen.svg)](https://www.python.org)
[![Docker](https://img.shields.io/badge/docker-compose-blue.svg)](docker-compose.yml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

Ploutos is an open-source, agent-powered options trading assistant. It polls real-time market data, computes technical indicators, reasons about directional bias using an LLM, and either **alerts you** or **auto-executes** — your choice.

Every decision the agent makes is logged with full reasoning for post-market analysis and continuous learning.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    API Gateway                       │
│              (Traefik + JWT auth)                    │
└──────────────────────┬──────────────────────────────┘
                       │
        ┌──────────────▼──────────────┐
        │       Internal Event Bus     │
        │  Redis Streams (local)       │
        │  Azure Service Bus (AKS)     │
        └──┬────────┬────────┬────────┘
           │        │        │
    ┌──────▼──┐ ┌───▼────┐ ┌▼──────────┐
    │ market- │ │ agent- │ │execution  │
    │  data   │ │reason  │ │ service   │
    └──────┬──┘ └───┬────┘ └┬──────────┘
           │        │       │
    ┌──────▼────────▼───────▼──────────┐
    │         observability-service     │
    │   PostgreSQL · DuckDB analytics   │
    └───────────────────────────────────┘
```

Each service is independently deployable, has a single team owner, and communicates exclusively through named events. No direct service-to-service calls.

---

## Services

| Service | Owner | Responsibility |
|---|---|---|
| `market-data` | Data team | Polygon WebSocket → computed features → publishes `market.snapshot` |
| `agent-reasoning` | Agent team | Consumes snapshots, runs strategy skill, calls LLM, publishes `agent.signal` |
| `execution` | Execution team | Consumes signals, runs RiskGuard, places orders via Schwab/TOS |
| `notification` | Notifications team | Consumes signals, delivers alerts via Telegram / webhook / email |
| `observability` | Platform team | Owns `reasoning_log` + `trade_log` tables, exposes analytics API |
| `gateway` | Platform team | Auth (JWT/OAuth2), routing, rate limiting |

---

## Quickstart (local)

### Prerequisites
- Docker + Docker Compose
- Python 3.11+
- A [Polygon.io](https://polygon.io) API key (free tier works for dev)
- A [Schwab Developer](https://developer.schwab.com) app (for live trading)
- Anthropic API key

### 1. Clone and configure

```bash
git clone https://github.com/YOUR_USERNAME/ploutos.git
cd ploutos
cp .env.example .env
# Edit .env with your API keys
```

### 2. Start all services

```bash
docker compose up --build
```

### 3. Check it's running

```bash
curl http://localhost:8080/health
```

The agent starts in **alert-only mode** by default. No trades will be placed until you set `EXECUTION_MODE=auto` in `.env`.

---

## Configuration

All configuration is via environment variables. See `.env.example` for the full list.

| Variable | Description | Default |
|---|---|---|
| `POLYGON_API_KEY` | Polygon.io API key | required |
| `ANTHROPIC_API_KEY` | Claude API key | required |
| `SCHWAB_API_KEY` | Schwab Developer app key | required for trading |
| `EXECUTION_MODE` | `alert` or `auto` | `alert` |
| `STRATEGY_SKILL` | Which skill to load | `spx_0dte` |
| `NOTIFICATION_CHANNEL` | `telegram`, `webhook`, `none` | `none` |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token | required if channel=telegram |
| `TELEGRAM_CHAT_ID` | Your Telegram chat ID | required if channel=telegram |

---

## Strategy Skills

Skills are the pluggable logic modules that tell the agent what to look for. The current skill is `spx_0dte` — a 0DTE SPX options strategy.

To add your own skill:
1. Create `services/agent-reasoning/src/skills/my_skill.py`
2. Implement the `StrategySkill` interface
3. Set `STRATEGY_SKILL=my_skill` in `.env`

See [docs/adding-a-skill.md](docs/adding-a-skill.md) for a full walkthrough.

---

## Post-Market Analysis

Every agent decision is stored in the `reasoning_log` table with the full feature snapshot and LLM rationale. After market close, query the analytics API:

```bash
curl http://localhost:8080/api/analysis/summary?date=today
```

Or connect DuckDB directly for ad-hoc queries:

```bash
docker compose exec observability python -m src.analytics.shell
```

---

## Roadmap

- [x] Market data service (Polygon WebSocket)
- [x] Agent reasoning service (Claude API)
- [x] Notification service interface
- [x] Observability schema + analytics
- [ ] Execution service (Schwab API integration)
- [ ] Web dashboard (real-time P&L, signal feed)
- [ ] Backtesting harness
- [ ] Additional strategy skills (earnings, swing)
- [ ] AKS Helm charts

---

## Contributing

We welcome contributions. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR.

Each service is independently owned — check the service README for context before diving in.

---

## Disclaimer

Ploutos is an experimental research tool. It is **not financial advice**. Options trading involves substantial risk of loss. Always paper-trade and validate any strategy before risking real capital. The authors are not responsible for any financial losses.

---

## License

Apache 2.0 — see [LICENSE](LICENSE) for details.

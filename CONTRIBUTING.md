# Contributing to Ploutos

Thank you for your interest! Ploutos is built on the idea that each service has a clear owner and a clean interface. Please read this before opening a PR.

## Service ownership

| Service | Owner label | What changes belong here |
|---|---|---|
| `market-data` | `team/data` | Data sources, indicator calculation, feature schema |
| `agent-reasoning` | `team/agent` | Strategy skills, LLM prompts, signal logic |
| `execution` | `team/execution` | Broker adapters, risk guards, position management |
| `notification` | `team/notifications` | Alert channels, message formatting |
| `observability` | `team/platform` | DB schema, analytics endpoints, migrations |
| `libs/ploutos-core` | `team/platform` | Shared event schemas, event bus interface |

## Ground rules

1. **Never break the event schema without a migration path.** `ploutos-core` events are the contract between services. Adding optional fields is fine. Removing or renaming fields requires a deprecation notice in the PR.

2. **Each service must pass its own tests independently.** `cd services/market-data && pytest` must work without other services running.

3. **No direct service-to-service calls.** Services communicate through the event bus only (except observability, which exposes a REST API for writes).

4. **Strategy skills live in `agent-reasoning/src/skills/`.** Adding a new skill does not require changes to any other service.

5. **All secrets via environment variables.** Never hardcode API keys, tokens, or credentials.

## Setting up locally

```bash
git clone https://github.com/YOUR_USERNAME/ploutos.git
cd ploutos
cp .env.example .env   # fill in your keys
docker compose up --build
```

## Running tests

```bash
# All services
./scripts/test-all.sh

# Single service
cd services/market-data
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/
```

## Opening a PR

- Branch from `main`
- Name your branch: `feat/your-feature` or `fix/your-fix`
- Fill in the PR template
- Tag the relevant service owner label

## Adding a new strategy skill

1. Create `services/agent-reasoning/src/skills/my_skill.py`
2. Subclass `StrategySkill`
3. Implement `system_prompt()`, `pre_filter()`, and optionally `suggested_trade()`
4. Register it in `_REGISTRY` in `base.py`
5. Set `STRATEGY_SKILL=my_skill` in `.env`
6. Write at least one unit test in `services/agent-reasoning/tests/`

See [docs/adding-a-skill.md](docs/adding-a-skill.md) for a full walkthrough.

## Adding a new notification channel

1. Create a class in `services/notification/src/main.py` that extends `NotificationChannel`
2. Implement `send()` and `close()`
3. Add it to `build_channel()` factory

## Code style

- Python 3.11+
- `ruff` for linting: `ruff check .`
- `mypy` for type checking: `mypy src/`
- Docstrings on all public classes and methods

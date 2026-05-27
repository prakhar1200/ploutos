# Adding a Strategy Skill

A strategy skill is a self-contained module that tells the agent what to look for in the market. The 0DTE SPX skill is the reference implementation.

## Steps

### 1. Create the skill file

```bash
touch services/agent-reasoning/src/skills/my_skill.py
```

### 2. Implement the interface

```python
from .base import StrategySkill
from ploutos_core.events.schemas import MarketSnapshotEvent

class MySkill(StrategySkill):
    version = "0.1.0"
    name    = "my_skill"

    def system_prompt(self) -> str:
        return """
        You are a trading analyst. Look for X, Y, Z setups.
        Return JSON: {"direction": "BULLISH"|"BEARISH"|"NO_SETUP", "confidence": 0.0-1.0, "rationale": "..."}
        """

    def pre_filter(self, snapshot: MarketSnapshotEvent) -> bool:
        # Return False to skip the LLM call entirely
        return snapshot.features.rsi_14 is not None

    def suggested_trade(self, snapshot, direction) -> dict | None:
        # Optional: return a trade suggestion dict
        return None
```

### 3. Register it

In `services/agent-reasoning/src/skills/base.py`, add to `_REGISTRY`:

```python
from .my_skill import MySkill

_REGISTRY: dict[str, type[StrategySkill]] = {
    "spx_0dte": SPX0DTESkill,
    "my_skill":  MySkill,      # ← add this
}
```

### 4. Activate it

```bash
# in .env
STRATEGY_SKILL=my_skill
```

### 5. Write a test

```python
# services/agent-reasoning/tests/test_my_skill.py
from src.skills.base import load_skill
from ploutos_core.events.schemas import MarketSnapshotEvent, MarketFeatures

def test_pre_filter_passes_with_rsi():
    skill = load_skill("my_skill")
    snapshot = MarketSnapshotEvent(
        price=5000, open=4990, high=5010, low=4980, volume=1000000,
        features=MarketFeatures(rsi_14=45.0, volume_ratio=1.1)
    )
    assert skill.pre_filter(snapshot) is True
```

## Tips

- Keep `pre_filter()` fast and dependency-free. It runs on every tick.
- The system prompt is the most important part. Iterate on it using the `reasoning_log` post-market.
- Add `extra` fields to `MarketFeatures` if your skill needs indicators not currently computed.
- Version your skill (`version = "0.2.0"`) whenever you change the system prompt — the version is stored in `reasoning_log.skill_version` so you can compare performance across versions.

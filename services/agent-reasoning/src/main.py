"""agent-reasoning-service entrypoint."""

import asyncio
import logging
import os
import signal

from .reasoner import AgentReasoner

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
log = logging.getLogger("agent-reasoning")


async def main() -> None:
    log.info("Ploutos agent-reasoning-service starting")
    reasoner   = AgentReasoner.from_env()
    stop_event = asyncio.Event()

    def _handle_shutdown(*_):
        log.info("shutdown signal received")
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT,  _handle_shutdown)

    await reasoner.run(stop_event)
    await reasoner.close()
    log.info("agent-reasoning-service stopped")


if __name__ == "__main__":
    asyncio.run(main())

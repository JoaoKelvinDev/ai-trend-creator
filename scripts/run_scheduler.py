"""Executa continuamente o scheduler local, sem iniciar a API."""

import asyncio
import signal
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from backend.app.core.config import get_settings
from backend.app.db.session import close_db, init_db
from backend.app.workers.scheduler import DailyPipelineScheduler


async def main() -> int:
    settings = get_settings()
    if not settings.SCHEDULER_ENABLED:
        print("SCHEDULER_ENABLED=false; scheduler não iniciado.")
        return 2

    await init_db()
    scheduler = DailyPipelineScheduler(settings=settings)
    await scheduler.start()
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stopped.set)
        except NotImplementedError:
            pass

    try:
        await stopped.wait()
    finally:
        await scheduler.shutdown()
        await close_db()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

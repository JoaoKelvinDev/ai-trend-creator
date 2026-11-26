"""Executa manualmente a rotina diária uma vez."""

import asyncio
import json
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from backend.app.application.use_cases import _run_daily_pipeline_async


async def main() -> int:
    result = await _run_daily_pipeline_async()
    print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    return 0 if result.status == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

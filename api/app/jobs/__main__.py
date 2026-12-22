"""`python -m app.jobs [purge|replay|all]` runs the nightly jobs once, on demand (`make purge`)."""

from __future__ import annotations

import asyncio
import sys

from app.config import get_settings
from app.db.pools import Pools
from app.jobs.runner import run_maintenance
from app.kb.read.service import KbReadService
from app.kb.read.source import PgKbSource
from app.safety.logging import configure_logging


async def main(which: str) -> int:
    settings = get_settings()
    configure_logging()
    pools = Pools(settings)
    try:
        engine = pools.admin_engine()
        kb = KbReadService(PgKbSource(engine, settings.app_release), settings.app_release)
        out = await run_maintenance(
            engine, kb, settings, purge=which in ("purge", "all"), replay=which in ("replay", "all")
        )
    finally:
        await pools.dispose()
    print("skipped: another worker holds the lock" if out is None else out)
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    if arg not in ("purge", "replay", "all"):
        raise SystemExit("usage: python -m app.jobs [purge|replay|all]")
    raise SystemExit(asyncio.run(main(arg)))

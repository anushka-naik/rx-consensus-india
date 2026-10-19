"""Runs every page in samples/demo/ through the full pipeline once, so
the demo can replay OCR + MedGemma results instantly instead of waiting
on CPU inference live.

Usage (from the repo root, with Ollama running):

    python scripts/prewarm_demo_cache.py            # only fill missing blocks
    python scripts/prewarm_demo_cache.py --refresh  # recompute everything

Use --refresh after changing pipeline code or extraction prompts --
the cache has no automatic invalidation (see api/cache.py).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api import main  # noqa: E402
from api.blocks import BLOCKS, configured_blocks
from pipeline.output_templates import DEFAULT_TEMPLATE, output_cache_key  # noqa: E402
from api.cache import DEFAULT_CACHE_DIR, BlockCache, image_key  # noqa: E402
from api.graph import execute_run  # noqa: E402
from api.run_state import create_run, get_run  # noqa: E402


def prewarm(refresh: bool) -> int:
    samples = main._sample_paths()
    if not samples:
        print(f"No .png/.jpg pages found in {main.SAMPLES_DIR}")
        return 1

    failures = 0
    for name, path in samples.items():
        print(f"\n{name}")
        start = time.monotonic()
        cache = BlockCache(
            DEFAULT_CACHE_DIR, image_key(path.read_bytes()), read=not refresh, replay_delay=0, variant=output_cache_key(True, DEFAULT_TEMPLATE)
        )
        state = create_run()
        asyncio.run(execute_run(state.run_id, configured_blocks(True, DEFAULT_TEMPLATE), set(BLOCKS), str(path), cache=cache))
        for event in get_run(state.run_id).events:
            if "block_id" not in event or event["status"] == "running":
                continue
            detail = "cached" if event.get("cached") else event.get("error") or event.get("reason") or ""
            print(f"  {event['status']:<8} {event['block_id']:<32} {detail}")
            if event["status"] in {"error", "skipped"}:
                failures += 1
        print(f"  ({time.monotonic() - start:.1f}s)")

    if failures:
        print(f"\n{failures} block(s) failed -- those will run live (and may fail again) in the demo.")
    return 1 if failures else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--refresh", action="store_true", help="recompute even cached blocks")
    sys.exit(prewarm(parser.parse_args().refresh))

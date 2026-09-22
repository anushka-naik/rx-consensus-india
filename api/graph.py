"""Executes the fixed pipeline DAG for one run: computes which blocks
are reachable given the caller's enabled set, runs them in topological
order (independent branches concurrently via asyncio.gather), and
records one event per state transition into RunState for SSE
streaming/replay.
"""

from __future__ import annotations

import asyncio

from api.blocks import Block
from api.run_state import record_event


def reachable_blocks(blocks: dict[str, Block], enabled: set[str]) -> set[str]:
    """A block is reachable if it's enabled and every block it depends
    on is reachable. Fixed-point over the (small, fixed) DAG."""
    reachable: set[str] = set()
    changed = True
    while changed:
        changed = False
        for block_id, block in blocks.items():
            if block_id in reachable or block_id not in enabled:
                continue
            if all(dep in reachable for dep in block.depends_on):
                reachable.add(block_id)
                changed = True
    return reachable


async def execute_run(
    run_id: str,
    blocks: dict[str, Block],
    enabled: set[str],
    image_path: str,
) -> None:
    to_run = reachable_blocks(blocks, enabled)
    outputs: dict[str, dict] = {"__input__": {"image_path": image_path}}
    done: set[str] = set()
    failed: set[str] = set()
    loop = asyncio.get_running_loop()

    def gather_inputs(block: Block) -> dict:
        merged: dict = {}
        for dep in block.depends_on or ("__input__",):
            merged.update(outputs[dep])
        return merged

    async def run_one(block_id: str) -> None:
        block = blocks[block_id]
        record_event(run_id, {"block_id": block_id, "status": "running"})
        try:
            result = await loop.run_in_executor(None, block.run, gather_inputs(block))
            outputs[block_id] = result
            done.add(block_id)
            public = block.to_public(result) if block.to_public else result
            record_event(run_id, {"block_id": block_id, "status": "done", "output": public})
        except Exception as exc:  # noqa: BLE001 -- surfaced to the client, not swallowed
            failed.add(block_id)
            record_event(run_id, {"block_id": block_id, "status": "error", "error": str(exc)})

    remaining = set(to_run)
    while remaining:
        skip_now = [b for b in remaining if any(d in failed for d in blocks[b].depends_on)]
        for block_id in skip_now:
            remaining.discard(block_id)
            failed.add(block_id)
            record_event(
                run_id, {"block_id": block_id, "status": "skipped", "reason": "upstream error"}
            )

        ready = [b for b in remaining if all(d in done for d in blocks[b].depends_on)]
        if not ready:
            if skip_now:
                continue
            break
        for block_id in ready:
            remaining.discard(block_id)
        await asyncio.gather(*[run_one(b) for b in ready])

    record_event(run_id, {"status": "complete"})

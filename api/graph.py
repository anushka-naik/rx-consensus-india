"""Executes the fixed pipeline DAG for one run: computes which blocks
are reachable given the caller's enabled set, runs them in topological
order (independent branches concurrently via asyncio.gather), and
records one event per state transition into RunState for SSE
streaming/replay.

Blocks with `any_deps=True` (e.g. the agreement block) are reachable
when at least one dependency is, wait until every reachable dependency
has settled, run if at least one succeeded, and receive their inputs
keyed by dependency id (`inputs["by_dep"]`) instead of merged.
"""

from __future__ import annotations

import asyncio

from api.blocks import Block
from api.cache import BlockCache
from api.run_state import record_event
from pipeline.ollama_client import inference_trace, progress_updates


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
            deps_ok = (
                any(dep in reachable for dep in block.depends_on)
                if block.any_deps
                else all(dep in reachable for dep in block.depends_on)
            )
            if deps_ok:
                reachable.add(block_id)
                changed = True
    return reachable


async def execute_run(
    run_id: str,
    blocks: dict[str, Block],
    enabled: set[str],
    image_path: str,
    cache: BlockCache | None = None,
) -> None:
    to_run = reachable_blocks(blocks, enabled)
    outputs: dict[str, dict] = {"__input__": {"image_path": image_path}}
    done: set[str] = set()
    failed: set[str] = set()
    loop = asyncio.get_running_loop()

    def live_deps(block: Block) -> list[str]:
        return [d for d in block.depends_on if d in to_run]

    def gather_inputs(block: Block) -> dict:
        if block.any_deps:
            return {"by_dep": {d: outputs[d] for d in live_deps(block) if d in done}}
        merged: dict = {}
        for dep in block.depends_on or ("__input__",):
            merged.update(outputs[dep])
        return merged

    async def run_one(block_id: str) -> None:
        block = blocks[block_id]
        record_event(run_id, {"block_id": block_id, "status": "running"})
        try:
            use_cache = cache is not None and block.cacheable
            result = cache.load(block_id) if use_cache else None
            cached = result is not None
            if cached:
                await asyncio.sleep(cache.replay_delay)
            else:
                inputs = gather_inputs(block)

                def invoke():
                    def progress(detail):
                        loop.call_soon_threadsafe(
                            record_event, run_id,
                            {"block_id": block_id, "status": "running", "detail": detail},
                        )
                    with progress_updates(progress), inference_trace() as trace:
                        result = block.run(inputs)
                        if trace:
                            result = {**result, "inference": trace}
                        return result

                result = await loop.run_in_executor(None, invoke)
                if use_cache:
                    cache.save(block_id, result)
            outputs[block_id] = result
            done.add(block_id)
            public = block.to_public(result) if block.to_public else result
            record_event(
                run_id,
                {"block_id": block_id, "status": "done", "output": public, "cached": cached},
            )
        except Exception as exc:  # noqa: BLE001 -- surfaced to the client, not swallowed
            failed.add(block_id)
            event = {"block_id": block_id, "status": "error", "error": str(exc)}
            if getattr(exc, "error_code", None):
                event.update(error_code=exc.error_code, partial_output=exc.partial_output, inference=exc.inference)
            record_event(run_id, event)

    def should_skip(block_id: str) -> bool:
        block = blocks[block_id]
        if block.any_deps:
            return all(d in failed for d in live_deps(block))
        return any(d in failed for d in block.depends_on)

    def is_ready(block_id: str) -> bool:
        block = blocks[block_id]
        if block.any_deps:
            return all(d in done or d in failed for d in live_deps(block))
        return all(d in done for d in block.depends_on)

    remaining = set(to_run)
    while remaining:
        # Propagate skips to a fixed point, so a failure is fully pushed
        # downstream before any any_deps block is judged ready.
        while skip_now := [b for b in remaining if should_skip(b)]:
            for block_id in skip_now:
                remaining.discard(block_id)
                failed.add(block_id)
                record_event(
                    run_id, {"block_id": block_id, "status": "skipped", "reason": "upstream error"}
                )

        ready = [b for b in remaining if is_ready(b)]
        if not ready:
            break
        for block_id in ready:
            remaining.discard(block_id)
        await asyncio.gather(*[run_one(b) for b in ready])

    record_event(run_id, {"status": "complete"})

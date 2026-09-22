"""Tests for the DAG executor's pruning, ordering, and error-isolation
behavior, using lightweight fake blocks (no real model calls, so these
stay fast)."""

import asyncio

from api.blocks import Block
from api.graph import execute_run, reachable_blocks
from api.run_state import create_run, get_run


def _fake_blocks() -> dict[str, Block]:
    return {
        "condition": Block(
            id="condition", kind="condition", label="Condition",
            depends_on=(), run=lambda inputs: {"conditioned": "img"},
        ),
        "ocr_a": Block(
            id="ocr_a", kind="ocr", label="OCR A", depends_on=("condition",),
            slot="ocr", run=lambda inputs: {"text": "hello"},
        ),
        "ocr_b": Block(
            id="ocr_b", kind="ocr", label="OCR B", depends_on=("condition",),
            slot="ocr", run=lambda inputs: {"text": "world"},
        ),
        "extract_a": Block(
            id="extract_a", kind="extract", label="Extract A",
            depends_on=("ocr_a",), run=lambda inputs: {"fields": inputs["text"]},
        ),
        "extract_b": Block(
            id="extract_b", kind="extract", label="Extract B",
            depends_on=("ocr_b",), run=lambda inputs: {"fields": inputs["text"]},
        ),
    }


def test_reachable_blocks_prunes_disabled_branch():
    blocks = _fake_blocks()
    reachable = reachable_blocks(
        blocks, {"condition", "ocr_a", "extract_a", "extract_b"}
    )
    # extract_b's only dependency (ocr_b) wasn't enabled, so it's unreachable
    assert reachable == {"condition", "ocr_a", "extract_a"}


def test_execute_run_full_graph_completes_in_topological_order():
    blocks = _fake_blocks()
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), "fake.png"))

    events = get_run(state.run_id).events
    done_order = [e["block_id"] for e in events if e.get("status") == "done"]

    assert done_order.index("condition") < done_order.index("ocr_a")
    assert done_order.index("condition") < done_order.index("ocr_b")
    assert done_order.index("ocr_a") < done_order.index("extract_a")
    assert done_order.index("ocr_b") < done_order.index("extract_b")
    assert events[-1] == {"status": "complete"}


def test_execute_run_isolates_branch_error():
    blocks = _fake_blocks()

    def _boom(inputs: dict) -> dict:
        raise RuntimeError("boom")

    blocks["ocr_a"] = Block(
        id="ocr_a", kind="ocr", label="OCR A", depends_on=("condition",),
        slot="ocr", run=_boom,
    )
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), "fake.png"))

    events = {e["block_id"]: e for e in get_run(state.run_id).events if "block_id" in e}
    assert events["ocr_a"]["status"] == "error"
    assert events["extract_a"]["status"] == "skipped"
    assert events["ocr_b"]["status"] == "done"
    assert events["extract_b"]["status"] == "done"

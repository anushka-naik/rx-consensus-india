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


def _with_merge_block(blocks: dict[str, Block]) -> dict[str, Block]:
    blocks["merge"] = Block(
        id="merge", kind="agree", label="Merge",
        depends_on=("extract_a", "extract_b"), any_deps=True,
        run=lambda inputs: {"seen": sorted(inputs["by_dep"])},
    )
    return blocks


def _events_by_block(run_id: str) -> dict[str, dict]:
    return {e["block_id"]: e for e in get_run(run_id).events if "block_id" in e}


def test_any_deps_block_reachable_with_one_dependency_and_gets_inputs_by_dep():
    blocks = _with_merge_block(_fake_blocks())
    enabled = {"condition", "ocr_a", "extract_a", "merge"}
    assert reachable_blocks(blocks, enabled) == enabled

    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, enabled, "fake.png"))
    merge = _events_by_block(state.run_id)["merge"]
    assert merge["status"] == "done"
    assert merge["output"] == {"seen": ["extract_a"]}


def test_any_deps_block_waits_for_all_reachable_deps_and_tolerates_one_failure():
    blocks = _with_merge_block(_fake_blocks())

    def _boom(inputs: dict) -> dict:
        raise RuntimeError("boom")

    blocks["extract_b"] = Block(
        id="extract_b", kind="extract", label="Extract B",
        depends_on=("ocr_b",), run=_boom,
    )
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), "fake.png"))
    merge = _events_by_block(state.run_id)["merge"]
    assert merge["status"] == "done"
    assert merge["output"] == {"seen": ["extract_a"]}


def test_any_deps_block_skipped_when_every_dep_failed():
    blocks = _with_merge_block(_fake_blocks())

    def _boom(inputs: dict) -> dict:
        raise RuntimeError("boom")

    blocks["condition"] = Block(
        id="condition", kind="condition", label="Condition", depends_on=(), run=_boom,
    )
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), "fake.png"))
    assert _events_by_block(state.run_id)["merge"]["status"] == "skipped"


def test_cache_hit_replays_result_without_running_block(tmp_path):
    from api.cache import BlockCache

    calls = []
    blocks = _fake_blocks()
    blocks["ocr_a"] = Block(
        id="ocr_a", kind="ocr", label="OCR A", depends_on=("condition",),
        slot="ocr", run=lambda inputs: calls.append(1) or {"text": "hello"},
    )
    enabled = {"condition", "ocr_a", "extract_a"}
    cache = BlockCache(tmp_path, key="img1", read=True, replay_delay=0)

    first = create_run()
    asyncio.run(execute_run(first.run_id, blocks, enabled, "fake.png", cache=cache))
    second = create_run()
    asyncio.run(execute_run(second.run_id, blocks, enabled, "fake.png", cache=cache))

    assert len(calls) == 1
    replayed = _events_by_block(second.run_id)
    assert replayed["ocr_a"]["cached"] is True
    assert replayed["extract_a"]["output"] == {"fields": "hello"}


def test_cache_read_disabled_reruns_and_refreshes(tmp_path):
    from api.cache import BlockCache

    blocks = _fake_blocks()
    enabled = {"condition", "ocr_a"}
    asyncio.run(execute_run(create_run().run_id, blocks, enabled, "fake.png",
                            cache=BlockCache(tmp_path, key="img1", read=True, replay_delay=0)))
    blocks["ocr_a"] = Block(
        id="ocr_a", kind="ocr", label="OCR A", depends_on=("condition",),
        slot="ocr", run=lambda inputs: {"text": "fresh"},
    )
    live = create_run()
    asyncio.run(execute_run(live.run_id, blocks, enabled, "fake.png",
                            cache=BlockCache(tmp_path, key="img1", read=False, replay_delay=0)))
    assert _events_by_block(live.run_id)["ocr_a"]["cached"] is False

    replay = create_run()
    asyncio.run(execute_run(replay.run_id, blocks, enabled, "fake.png",
                            cache=BlockCache(tmp_path, key="img1", read=True, replay_delay=0)))
    assert _events_by_block(replay.run_id)["ocr_a"]["output"] == {"text": "fresh"}


def test_inference_progress_reaches_sse_before_terminal_result():
    from pipeline.ollama_client import _notify

    def infer(inputs):
        _notify("Waiting for the local MedGemma slot…")
        _notify("MedGemma is generating · 100 characters received")
        return {"text": "complete"}

    blocks = {"read": Block(id="read", kind="extract", label="Read", depends_on=(), run=infer)}
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), "fake.png"))
    events = get_run(state.run_id).events
    progress = [e["detail"] for e in events if e.get("detail")]
    assert progress == ["Waiting for the local MedGemma slot…", "MedGemma is generating · 100 characters received"]
    assert events[-2]["status"] == "done"
    assert events[-1] == {"status": "complete"}


def test_repetition_failure_keeps_diagnostics_out_of_outputs_and_allows_sibling():
    from pipeline.ollama_client import RepetitionError

    def fail(inputs):
        exc = RepetitionError('Reading unavailable', 'unverified partial')
        exc.inference = [{'attempt': 1, 'outcome': 'repetition_abort'}]
        raise exc

    blocks = {
        'image': Block(id='image', kind='extract', label='Image', depends_on=(), run=fail),
        'ocr': Block(id='ocr', kind='ocr', label='OCR', depends_on=(), run=lambda _: {'text': 'OCR result'}),
    }
    state = create_run()
    asyncio.run(execute_run(state.run_id, blocks, set(blocks), 'fake.png'))
    by_block = _events_by_block(state.run_id)
    assert by_block['image']['status'] == 'error'
    assert by_block['image']['error_code'] == 'model_repetition'
    assert by_block['image']['partial_output'] == 'unverified partial'
    assert 'output' not in by_block['image']
    assert by_block['ocr']['status'] == 'done'
    assert state.events[-1] == {'status': 'complete'}

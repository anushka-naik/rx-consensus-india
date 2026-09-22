"""End-to-end test through the real HTTP layer: upload the sample
image, start a run, read the SSE stream to completion, and check
structural guarantees (topological order, a 'complete' terminator)
that must hold regardless of whether MedGemma/Ollama happens to be
running -- extraction-block outcomes are asserted as merely "done or
error", never as unreachable or absent (see spec section 7).

Uses `with TestClient(app) as client:` (not a bare TestClient(app))
-- without entering the context manager, the ASGI lifespan/portal
isn't held open across the separate POST and streaming-GET calls, so
the fire-and-forget `asyncio.create_task` behind POST /pipeline/run
never gets scheduled time to progress and the events stream hangs
forever. This was confirmed by direct comparison during development:
identical scenario, hangs indefinitely without `with`, completes in
~6s with it.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app

SAMPLE_IMAGE = Path(__file__).resolve().parents[2] / "samples" / "placeholder_smoke_test.png"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _read_all_events(client: TestClient, run_id: str) -> list[dict]:
    events = []
    with client.stream("GET", f"/api/pipeline/run/{run_id}/events") as response:
        for line in response.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            events.append(json.loads(line[len("data: "):]))
    return events


def test_full_run_reaches_complete_in_topological_order(client: TestClient):
    with open(SAMPLE_IMAGE, "rb") as f:
        response = client.post(
            "/api/pipeline/run",
            files={"image": ("sample.png", f, "image/png")},
            data={
                "enabled_blocks": json.dumps(
                    [
                        "condition",
                        "ocr_doctr",
                        "ocr_easyocr_hindi",
                        "extract_medgemma_text_doctr",
                        "extract_medgemma_text_easyocr",
                        "extract_medgemma_image",
                    ]
                )
            },
        )
    assert response.status_code == 202
    run_id = response.json()["run_id"]

    events = _read_all_events(client, run_id)
    assert events[-1] == {"status": "complete"}

    by_block = {e["block_id"]: e["status"] for e in events if "block_id" in e}
    assert by_block["condition"] == "done"
    assert by_block["ocr_doctr"] == "done"
    assert by_block["ocr_easyocr_hindi"] == "done"
    assert by_block["extract_medgemma_text_doctr"] in {"done", "error"}
    assert by_block["extract_medgemma_image"] in {"done", "error"}

    done_order = [e["block_id"] for e in events if e.get("status") == "done"]
    assert done_order.index("condition") < done_order.index("ocr_doctr")


def test_rejects_non_image_upload(client: TestClient):
    response = client.post(
        "/api/pipeline/run",
        files={"image": ("notes.txt", b"hello", "text/plain")},
        data={"enabled_blocks": json.dumps(["condition"])},
    )
    assert response.status_code == 400

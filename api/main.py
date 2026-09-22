"""FastAPI app for the pipeline demo. See
docs/superpowers/specs/2026-09-22-pipeline-demo-web-app-design.md.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from api.blocks import BLOCKS
from api.graph import execute_run
from api.run_state import create_run, get_run

app = FastAPI(title="Pipeline demo API")

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg"}


@app.get("/api/blocks")
def list_blocks() -> list[dict]:
    return [
        {
            "id": b.id,
            "kind": b.kind,
            "label": b.label,
            "depends_on": list(b.depends_on),
            "slot": b.slot,
        }
        for b in BLOCKS.values()
    ]


@app.post("/api/pipeline/run", status_code=202)
async def start_run(
    image: UploadFile = File(...),
    enabled_blocks: str = Form(...),
) -> dict:
    if image.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(400, f"unsupported content type: {image.content_type}")
    data = await image.read()
    if not data:
        raise HTTPException(400, "empty file")
    try:
        enabled = set(json.loads(enabled_blocks))
    except json.JSONDecodeError:
        raise HTTPException(400, "enabled_blocks must be a JSON array of block ids")

    suffix = Path(image.filename or "upload.png").suffix or ".png"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.write(data)
    tmp.close()

    state = create_run()
    asyncio.create_task(_run_and_cleanup(state.run_id, enabled, tmp.name))
    return {"run_id": state.run_id}


async def _run_and_cleanup(run_id: str, enabled: set[str], image_path: str) -> None:
    try:
        await execute_run(run_id, BLOCKS, enabled, image_path)
    finally:
        Path(image_path).unlink(missing_ok=True)


@app.get("/api/pipeline/run/{run_id}/events")
async def stream_events(run_id: str):
    state = get_run(run_id)
    if state is None:
        raise HTTPException(404, "unknown run_id")

    async def event_stream():
        sent = 0
        while True:
            while sent < len(state.events):
                event = state.events[sent]
                sent += 1
                yield f"data: {json.dumps(event, default=str)}\n\n"
                if event.get("status") == "complete":
                    return
            if state.complete:
                return
            await asyncio.sleep(0.1)

    return StreamingResponse(event_stream(), media_type="text/event-stream")

"""FastAPI app for the pipeline demo. See
docs/superpowers/specs/2026-09-22-pipeline-demo-web-app-design.md.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from api import cache as cache_mod
from api.blocks import BLOCKS
from api.cache import BlockCache, image_key
from api.graph import execute_run
from api.run_state import create_run, get_run

app = FastAPI(title="Pipeline demo API")

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg"}
SAMPLE_SUFFIXES = {".png", ".jpg", ".jpeg"}
SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples" / "demo"


def _sample_paths() -> dict[str, Path]:
    if not SAMPLES_DIR.exists():
        return {}
    return {
        p.name: p
        for p in sorted(SAMPLES_DIR.iterdir())
        if p.suffix.lower() in SAMPLE_SUFFIXES
    }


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


@app.get("/api/samples")
def list_samples() -> list[dict]:
    """Pre-loaded demo pages from samples/demo/, with how many blocks
    already have cached results for each (see scripts/prewarm_demo_cache.py)."""
    cacheable = [b.id for b in BLOCKS.values() if b.cacheable]
    out = []
    for name, path in _sample_paths().items():
        cached = BlockCache(cache_mod.DEFAULT_CACHE_DIR, image_key(path.read_bytes())).cached_blocks()
        out.append(
            {
                "name": name,
                "cached_blocks": len(set(cached) & set(cacheable)),
                "total_blocks": len(cacheable),
            }
        )
    return out


@app.get("/api/samples/{name}/image")
def sample_image(name: str) -> FileResponse:
    path = _sample_paths().get(name)
    if path is None:
        raise HTTPException(404, "unknown sample")
    return FileResponse(path)


@app.post("/api/pipeline/run", status_code=202)
async def start_run(
    enabled_blocks: str = Form(...),
    image: UploadFile | None = File(None),
    sample: str | None = Form(None),
    use_cache: bool = Form(True),
) -> dict:
    """Runs either an uploaded image or a named sample from samples/demo/.
    Results are always written to the cache; `use_cache` controls whether
    existing cached results are replayed (true) or recomputed live (false)."""
    if (image is None) == (sample is None):
        raise HTTPException(400, "provide exactly one of image or sample")
    try:
        enabled = set(json.loads(enabled_blocks))
    except json.JSONDecodeError:
        raise HTTPException(400, "enabled_blocks must be a JSON array of block ids")

    if sample is not None:
        path = _sample_paths().get(sample)
        if path is None:
            raise HTTPException(404, "unknown sample")
        data = path.read_bytes()
        suffix = path.suffix
    else:
        if image.content_type not in ALLOWED_CONTENT_TYPES:
            raise HTTPException(400, f"unsupported content type: {image.content_type}")
        data = await image.read()
        if not data:
            raise HTTPException(400, "empty file")
        suffix = Path(image.filename or "upload.png").suffix or ".png"

    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.write(data)
    tmp.close()

    cache = BlockCache(cache_mod.DEFAULT_CACHE_DIR, image_key(data), read=use_cache)
    state = create_run()
    asyncio.create_task(_run_and_cleanup(state.run_id, enabled, tmp.name, cache))
    return {"run_id": state.run_id}


async def _run_and_cleanup(
    run_id: str, enabled: set[str], image_path: str, cache: BlockCache
) -> None:
    try:
        await execute_run(run_id, BLOCKS, enabled, image_path, cache=cache)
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

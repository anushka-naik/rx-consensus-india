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
from api.blocks import BLOCKS, Block, configured_blocks
from pipeline.output_templates import DEFAULT_TEMPLATE, PRESETS, output_cache_key, template_schema
from api.cache import BlockCache, image_key
from api.graph import execute_run
from api.run_state import create_run, get_run

from api.segmentation import router as segmentation_router

app = FastAPI(title="Pipeline demo API")
app.include_router(segmentation_router)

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
            "short_label": b.short_label,
        }
        for b in BLOCKS.values()
    ]


@app.get("/api/output-options")
def output_options() -> dict:
    return {"presets": PRESETS, "default_template": DEFAULT_TEMPLATE}


@app.get("/api/samples")
def list_samples() -> list[dict]:
    """Pre-loaded demo pages from samples/demo/, with how many blocks
    already have cached results for each (see scripts/prewarm_demo_cache.py)."""
    cacheable = [b.id for b in BLOCKS.values() if b.cacheable]
    out = []
    for name, path in _sample_paths().items():
        cached = BlockCache(cache_mod.DEFAULT_CACHE_DIR, image_key(path.read_bytes()), variant=output_cache_key(True, DEFAULT_TEMPLATE)).cached_blocks()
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
    structured_output: bool = Form(True),
    output_template: str | None = Form(None),
) -> dict:
    """Runs either an uploaded image or a named sample from samples/demo/.
    Results are always written to the cache; `use_cache` controls whether
    existing cached results are replayed (true) or recomputed live (false)."""
    if (image is None) == (sample is None):
        raise HTTPException(400, "provide exactly one of image or sample")
    try:
        parsed_enabled = json.loads(enabled_blocks)
        if not isinstance(parsed_enabled, list) or not all(isinstance(b, str) for b in parsed_enabled):
            raise ValueError("enabled_blocks must be an array of strings")
        enabled = set(parsed_enabled)
        if enabled - BLOCKS.keys():
            raise ValueError("unknown block id")
    except (json.JSONDecodeError, ValueError, TypeError):
        raise HTTPException(400, "enabled_blocks must be a JSON array of block ids")

    template = DEFAULT_TEMPLATE
    if structured_output:
        try:
            template = json.loads(output_template) if output_template is not None else DEFAULT_TEMPLATE
            template_schema(template)
        except (ValueError, TypeError, RecursionError) as exc:
            raise HTTPException(400, f"Invalid output template: {exc}")
    else:
        enabled = {b for b in enabled if BLOCKS[b].kind not in {"translate", "agree"}}
    blocks = configured_blocks(structured_output, template)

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

    cache = BlockCache(cache_mod.DEFAULT_CACHE_DIR, image_key(data), read=use_cache,
                       variant=output_cache_key(structured_output, template))
    state = create_run()
    asyncio.create_task(_run_and_cleanup(state.run_id, enabled, tmp.name, cache, blocks))
    return {"run_id": state.run_id}


async def _run_and_cleanup(
    run_id: str, enabled: set[str], image_path: str, cache: BlockCache,
    blocks: dict[str, Block] | None = None,
) -> None:
    try:
        await execute_run(run_id, blocks if blocks is not None else BLOCKS, enabled, image_path, cache=cache)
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

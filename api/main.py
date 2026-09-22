"""FastAPI app for the pipeline demo. See
docs/superpowers/specs/2026-09-22-pipeline-demo-web-app-design.md.
"""

from __future__ import annotations

from fastapi import FastAPI

from api.blocks import BLOCKS

app = FastAPI(title="Pipeline demo API")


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

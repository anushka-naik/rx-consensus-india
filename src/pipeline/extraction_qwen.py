"""Direct-image reading with Qwen2.5-VL, served locally through Ollama.

Uses the same chat client as MedGemma, so it shares the local model queue
and gets the same retry and timeout handling. The prompt asks for values
in their original script, so Devanagari reaches the translator as Devanagari.

Requires `ollama pull qwen2.5vl:7b`.
"""

import base64

import cv2
import numpy as np

from pipeline.extraction_medgemma import (
    PLAIN_TRANSCRIPTION_PROMPT,
    _parse_json_response,
    photo_output_prompt,
)
from pipeline.ollama_client import DEFAULT_TIMEOUT, chat
from pipeline.output_templates import template_schema

QWEN_MODEL = "qwen2.5vl:7b"


def _encode(image: np.ndarray) -> str | None:
    ok, buf = cv2.imencode(".png", image)
    return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None


def extract_fields_from_image_qwen(
    image: np.ndarray, timeout: float = DEFAULT_TIMEOUT, *, template: dict | None = None
) -> dict:
    b64_image = _encode(image)
    if b64_image is None:
        return {"error": "could not encode image for Qwen"}
    schema = template_schema(template) if template is not None else None
    response = chat(
        {
            "model": QWEN_MODEL,
            "messages": [
                {"role": "system", "content": photo_output_prompt(template)},
                {"role": "user", "content": "", "images": [b64_image]},
            ],
            "format": schema if schema is not None else "json",
            "stream": False,
        },
        timeout=timeout,
    )
    return _parse_json_response(response, schema)


def transcribe_image_qwen(image: np.ndarray, timeout: float = DEFAULT_TIMEOUT) -> dict:
    b64_image = _encode(image)
    if b64_image is None:
        return {"error": "could not encode image for Qwen"}
    response = chat(
        {
            "model": QWEN_MODEL,
            "stream": False,
            "messages": [
                {"role": "system", "content": PLAIN_TRANSCRIPTION_PROMPT},
                {"role": "user", "content": "Transcribe this page.", "images": [b64_image]},
            ],
        },
        timeout=timeout,
    )
    return {"text": response["message"]["content"], "structured": False}

"""Registry of models that read a page photo directly (no OCR step).

Each reader has two entry points, both taking the conditioned page image:
`read` returns structured fields (optionally constrained by an output
template), and `transcribe` returns plain text. `translator` names the
translation step that cleans up its output: "medgemma" or "sarvam".

To add a model, write its read and transcribe functions and add one entry
here. The API blocks, the agreement columns and the UI's reader picker are
all built from this list.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from pipeline.extraction_internvl import extract_fields_from_image_internvl, transcribe_image_internvl
from pipeline.extraction_medgemma import extract_fields_from_image, read_plain_text
from pipeline.extraction_qwen import extract_fields_from_image_qwen, transcribe_image_qwen


@dataclass(frozen=True)
class PhotoReader:
    key: str
    label: str
    read: Callable[..., dict]
    transcribe: Callable[[np.ndarray], dict]
    translator: str


PHOTO_READERS: tuple[PhotoReader, ...] = (
    PhotoReader(
        "medgemma", "MedGemma", extract_fields_from_image,
        transcribe=lambda image: read_plain_text(image=image), translator="medgemma",
    ),
    PhotoReader(
        "qwen", "Qwen2.5-VL", extract_fields_from_image_qwen,
        transcribe=transcribe_image_qwen, translator="sarvam",
    ),
    PhotoReader(
        "internvl3", "InternVL3", extract_fields_from_image_internvl,
        transcribe=transcribe_image_internvl, translator="sarvam",
    ),
)

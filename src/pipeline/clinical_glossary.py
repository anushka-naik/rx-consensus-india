"""Deterministic English equivalents for common Hindi prescription terms.

Applied to extracted strings before any translator runs, so units and
frequencies come out the same way every time (a translation model may
turn "गोली" into "bullet" or leave "मिग्र" untouched).
"""

from __future__ import annotations

import re
from typing import Callable

_PHRASES = [
    (re.compile(r"दिन\s*में\s*1\s*बार"), "once a day"),
    (re.compile(r"दिन\s*में\s*2\s*बार"), "twice a day"),
    (re.compile(r"दिन\s*में\s*(\d+)\s*बार"), r"\1 times a day"),
    (re.compile(r"रात\s*में\s*(\d+)?\s*बार"), "at night"),
    (re.compile(r"सुबह\s*-?\s*शाम"), "morning and evening"),
    (re.compile(r"खाने\s*के\s*बाद"), "after meals"),
    (re.compile(r"खाने\s*से\s*पहले"), "before meals"),
    (re.compile(r"खाली\s*पेट"), "on an empty stomach"),
    (re.compile(r"सुबह"), "morning"),
    (re.compile(r"शाम"), "evening"),
    (re.compile(r"गोलियाँ|गोलिया"), "tablets"),
    (re.compile(r"गोली"), "tablet"),
    (re.compile(r"कैप्सूल"), "capsule"),
    (re.compile(r"मिलीग्राम|मि\s*[.॰]?\s*ग्रा?\s*[.॰]?"), "mg"),
]


def normalize_clinical_terms(text: str) -> str:
    for pattern, replacement in _PHRASES:
        text = pattern.sub(replacement, text)
    return re.sub(r"\s+", " ", text).strip()


def map_strings(value, fn: Callable[[str], str]):
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        return {k: map_strings(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [map_strings(v, fn) for v in value]
    return value

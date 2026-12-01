"""Deterministic English equivalents for common Hindi prescription terms.

Applied to extracted strings before any translator runs, so units and
frequencies come out the same way every time (a translation model may
turn "गोली" into "bullet" or leave "मिग्र" untouched).
"""

from __future__ import annotations

import re
from typing import Callable

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Longest phrases first: each pattern sees what earlier ones left behind.
_PHRASES = [
    (re.compile(r"सप्ताह\s*में\s*1\s*बार|हफ़?्ते\s*में\s*1\s*बार"), "once a week"),
    (re.compile(r"सप्ताह\s*में\s*(\d+)\s*बार|हफ़?्ते\s*में\s*(\d+)\s*बार"), r"\1\2 times a week"),
    (re.compile(r"दिन\s*में\s*1\s*बार"), "once a day"),
    (re.compile(r"दिन\s*में\s*2\s*बार"), "twice a day"),
    (re.compile(r"दिन\s*में\s*3\s*बार"), "three times a day"),
    (re.compile(r"दिन\s*में\s*(\d+)\s*बार"), r"\1 times a day"),
    (re.compile(r"रात\s*में\s*1\s*बार"), "once at night"),
    (re.compile(r"सुबह\s*1\s*बार"), "once in the morning"),
    (re.compile(r"रात\s*में\s*(\d+)?\s*बार"), "at night"),
    (re.compile(r"सुबह\s*-?\s*शाम"), "morning and evening"),
    (re.compile(r"आवश्यकतानुसार|ज़?जरूरत\s*पड़?ड़ने\s*पर|जरूरत\s*होने\s*पर"), "as needed"),
    (re.compile(r"(दर्द|बुखार|सिरदर्द|जलन)\s*होने\s*पर"), "when needed"),
    (re.compile(r"(भोजन|खाने)\s*के\s*बाद"), "after meals"),
    (re.compile(r"(भोजन|खाने)\s*से\s*पहले"), "before meals"),
    (re.compile(r"(भोजन|खाने)\s*के\s*साथ"), "with meals"),
    (re.compile(r"नाश्ते\s*से\s*पहले"), "before breakfast"),
    (re.compile(r"नाश्ते\s*के\s*साथ"), "with breakfast"),
    (re.compile(r"सोने\s*से\s*पहले"), "before sleeping"),
    (re.compile(r"खाली\s*पेट"), "on an empty stomach"),
    (re.compile(r"रोज़?ाना|प्रतिदिन|रोज़?"), "daily"),
    (re.compile(r"सुबह"), "morning"),
    (re.compile(r"दोपहर"), "afternoon"),
    (re.compile(r"शाम"), "evening"),
    (re.compile(r"रात\s*में|रात"), "at night"),
    (re.compile(r"(\d+)\s*बार"), r"\1 times"),
    (re.compile(r"गोलियाँ|गोलिया"), "tablets"),
    (re.compile(r"गोली|टैबलेट|टेबलेट"), "tablet"),
    (re.compile(r"कैप्सूल"), "capsule"),
    (re.compile(r"मिलीग्राम|मि\s*[.॰]?\s*ग्रा?\s*[.॰]?"), "mg"),
    (re.compile(r"किग्रा\.?|किलो"), "kg"),
    (re.compile(r"मि\.?\s*मी\.?\s*पारा"), "mmHg"),
    (re.compile(r"प्रति\s*मिनट"), "/min"),
    (re.compile("\u092b\u093c?\u093e\u0930\u0947\u0928\u0939\u093e\u0907\u091f"), "F"),  # फारेनहाइट / फ़ारेनहाइट
]


def normalize_clinical_terms(text: str) -> str:
    text = text.translate(_DEVANAGARI_DIGITS)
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

"""Experimental line-level reading with crop provenance and bounded OCR retries.

Coordinates always refer to the original image. No language model rewrites the
transcription; alternatives and manual edits remain separate evidence.
"""
from __future__ import annotations

import statistics
import unicodedata

import cv2
import numpy as np

from pipeline.ocr_indic_easyocr import _get_reader, READER_LOCK

MAX_LINES = 160


class LatinRecognizer:
    """Adapt the existing Latin OCR engine to the crop evidence interface."""
    def recognize(self, crop, **kwargs):
        from pipeline.ocr_baseline import run_ocr
        result = run_ocr(crop)
        scores = [word["confidence"] for page in result["export"]["pages"]
                  for block in page["blocks"] for line in block["lines"] for word in line["words"]]
        return [(None, result["text"], min(scores, default=0.0))]



def reading_order(boxes: list[list[int]]) -> list[list[int]]:
    """Split clear column gutters first; retain top-to-bottom order per column."""
    if not boxes:
        return []
    height = statistics.median(b[3] - b[1] for b in boxes)
    ordered = sorted(boxes, key=lambda b: b[0])
    right = ordered[0][2]
    for index, box in enumerate(ordered[1:], 1):
        if box[0] - right > 2 * height:
            return reading_order(ordered[:index]) + reading_order(ordered[index:])
        right = max(right, box[2])
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def line_boxes(boxes: list[list[int]], width: int, height: int) -> list[list[int]]:
    """Group adjacent detections on the same baseline without bridging gutters."""
    clean = []
    for x1, y1, x2, y2 in boxes:
        box = [max(0, int(x1)), max(0, int(y1)), min(width, int(x2)), min(height, int(y2))]
        if box[2] > box[0] and box[3] > box[1]:
            clean.append(box)
    groups: list[list[int]] = []
    for box in sorted(clean, key=lambda b: ((b[1] + b[3]) / 2, b[0])):
        match = None
        for group in groups:
            overlap = min(group[3], box[3]) - max(group[1], box[1])
            scale = min(group[3] - group[1], box[3] - box[1])
            gap = max(box[0] - group[2], group[0] - box[2], 0)
            if overlap >= .6 * scale and gap <= 1.5 * scale:
                match = group
                break
        if match is None:
            groups.append(box.copy())
        else:
            match[:] = [min(match[0], box[0]), min(match[1], box[1]), max(match[2], box[2]), max(match[3], box[3])]
    padded = []
    for x1, y1, x2, y2 in reading_order(groups):
        margin = max(3, round((y2 - y1) * .2))
        padded.append([max(0, x1-margin), max(0, y1-margin), min(width, x2+margin), min(height, y2+margin)])
    return padded


def _recognize(reader, crop: np.ndarray, variant: str) -> dict:
    # recognize() treats the entire crop as one text box; no second detector.
    results = reader.recognize(crop, detail=1, paragraph=False, decoder="beamsearch")
    text = " ".join(str(item[1]).strip() for item in results if str(item[1]).strip())
    confidence = min((float(item[2]) for item in results), default=0.0)
    return {"variant": variant, "text": text, "confidence": confidence}


def read_line(gray: np.ndarray, box: list[int], reader, retry: bool = False) -> dict:
    x1, y1, x2, y2 = box
    crop = gray[y1:y2, x1:x2]
    # Enlarge short lines for the recognizer, capped to avoid huge crop tensors.
    scale = min(3.0, max(1.0, 64 / crop.shape[0]), 2400 / crop.shape[1])
    if scale != 1:
        crop = cv2.resize(crop, (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))), interpolation=cv2.INTER_CUBIC)
    original = _recognize(reader, crop, "original")
    alternatives = [original]
    if retry or not original["text"] or original["confidence"] < .6:
        enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(crop)
        alternatives.append(_recognize(reader, enhanced, "local_contrast"))
    best = max(alternatives, key=lambda item: item["confidence"] if item["text"] else -1)
    disagreement = len({item["text"] for item in alternatives}) > 1
    return {"bbox": box, **best, "alternatives": alternatives,
            "needs_review": disagreement or not best["text"] or best["confidence"] < .6,
            "engine": "easyocr_hi", "status": "read" if best["text"] else "unreadable"}


def segment_and_read(gray: np.ndarray, region: list[int] | None = None, recognizer: str = "easyocr_hi") -> dict:
    if recognizer not in {"easyocr_hi", "doctr_latin"}:
        raise ValueError("Choose easyocr_hi or doctr_latin.")
    height, width = gray.shape
    with READER_LOCK:
        reader = _get_reader()
        if region is not None:
            boxes = [region]
        else:
            horizontal, free = reader.detect(gray)
            boxes = [[b[0], b[2], b[1], b[3]] for b in horizontal[0]]
            boxes += [[min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b)] for b in free[0]]
            boxes = line_boxes(boxes, width, height)
        if len(boxes) > MAX_LINES:
            raise ValueError(f"Detected {len(boxes)} lines; crop the page to at most {MAX_LINES} lines.")
        crop_reader = LatinRecognizer() if recognizer == "doctr_latin" else reader
        lines = []
        for index, box in enumerate(boxes):
            try:
                line = read_line(gray, box, crop_reader, retry=region is not None)
            except Exception as exc:
                # A failed line never erases successful siblings.
                line = {"bbox": box, "text": "", "confidence": 0, "alternatives": [],
                        "needs_review": True, "status": "error", "error": str(exc), "engine": "easyocr_hi"}
            lines.append({"id": f"L{index+1:03}", **line, "engine": recognizer})
    return {"lines": lines, "dimensions": [height, width], "recognizer": recognizer,
            "text": "\n".join(line["text"] or f"[unreadable:{line['id']}]" for line in lines),
            "note": "Experimental script-specific OCR. Confidence is an engine score, not an accuracy probability. Verify line boundaries and reading order."}


def transcript_metrics(prediction: str, reference: str) -> dict:
    def normalize(text):
        return " ".join(unicodedata.normalize("NFC", text).split())

    def distance(a, b):
        previous = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            current = [i]
            for j, y in enumerate(b, 1):
                current.append(min(current[-1] + 1, previous[j] + 1, previous[j-1] + (x != y)))
            previous = current
        return previous[-1]

    prediction, reference = normalize(prediction), normalize(reference)
    if not reference:
        raise ValueError("Reference transcript must not be empty.")
    char_errors = distance(prediction, reference)
    word_errors = distance(prediction.split(), reference.split())
    return {"cer": char_errors / len(reference), "wer": word_errors / len(reference.split()),
            "character_errors": char_errors, "word_errors": word_errors,
            "reference_characters": len(reference), "reference_words": len(reference.split()),
            "normalization": "NFC, whitespace collapsed; characters are Unicode code points"}

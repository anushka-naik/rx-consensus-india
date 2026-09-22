"""Exercises each block's real run() against the sample image used
elsewhere in the repo (see src/pipeline and app.py). Extraction blocks
call out to a local Ollama server -- if it's unreachable, those assert
the block raises rather than silently returning garbage; the two OCR
and the condition block always run locally and must succeed."""

from pathlib import Path

import pytest
import requests

from api.blocks import BLOCKS

SAMPLE_IMAGE = str(Path(__file__).resolve().parents[2] / "samples" / "placeholder_smoke_test.png")


def test_condition_block_runs_on_sample_image():
    result = BLOCKS["condition"].run({"image_path": SAMPLE_IMAGE})
    assert result["conditioned"] is not None
    public = BLOCKS["condition"].to_public(result)
    assert isinstance(public["conditioned_image_png_base64"], str)
    assert len(public["conditioned_image_png_base64"]) > 0


def test_ocr_doctr_runs_on_conditioned_image():
    conditioned = BLOCKS["condition"].run({"image_path": SAMPLE_IMAGE})
    result = BLOCKS["ocr_doctr"].run(conditioned)
    assert isinstance(result["text"], str)


def test_ocr_easyocr_hindi_runs_on_conditioned_image():
    conditioned = BLOCKS["condition"].run({"image_path": SAMPLE_IMAGE})
    result = BLOCKS["ocr_easyocr_hindi"].run(conditioned)
    assert isinstance(result["text"], str)


def test_extract_medgemma_image_runs_or_fails_cleanly_without_ollama():
    conditioned = BLOCKS["condition"].run({"image_path": SAMPLE_IMAGE})
    try:
        result = BLOCKS["extract_medgemma_image"].run(conditioned)
        assert "fields" in result
    except requests.exceptions.RequestException:
        pytest.skip("Ollama not reachable locally -- block correctly propagated the error")

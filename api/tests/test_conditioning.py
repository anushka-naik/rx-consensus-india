"""Conditioning must straighten small skew and never turn a page sideways.

Regression: cv2.minAreaRect reports upright pages as 90 degrees since
OpenCV 4.5, which rotated most demo pages by a quarter turn and crushed
OCR accuracy.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from pipeline.conditioning import _flatten_shadow, _rotate, condition_image, estimate_skew

DEMO = Path(__file__).resolve().parents[2] / "samples" / "demo"


def _text_page(h=600, w=900) -> np.ndarray:
    page = np.full((h, w), 255, np.uint8)
    for i, y in enumerate(range(60, h - 40, 45)):
        cv2.putText(page, f"Line {i} Paracetamol 650 mg twice daily", (40, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    return page


def test_upright_page_is_not_rotated():
    assert abs(estimate_skew(_text_page())) < 0.3


@pytest.mark.parametrize("angle", [-7.0, -2.5, 3.0, 8.0])
def test_small_skew_is_measured(angle):
    skewed = _rotate(_text_page(), angle, expand=True)
    # Undoing the skew means rotating by the opposite angle.
    assert estimate_skew(skewed) == pytest.approx(-angle, abs=0.6)


@pytest.mark.parametrize("name", sorted(p.name for p in DEMO.glob("*.png")))
def test_demo_pages_keep_their_orientation(name):
    original = cv2.imread(str(DEMO / name), cv2.IMREAD_GRAYSCALE)
    conditioned = condition_image(str(DEMO / name))
    # Same landscape/portrait orientation, and no more than a few percent larger.
    assert (conditioned.shape[1] > conditioned.shape[0]) == (original.shape[1] > original.shape[0])
    assert conditioned.shape[0] <= original.shape[0] * 1.1
    assert conditioned.shape[1] <= original.shape[1] * 1.1
    # The content itself must still line up with the original page: a
    # quarter turn inside the same canvas keeps the shape but not this.
    # Compared at page-layout scale (24x18), where a small deskew barely
    # changes anything but a quarter turn moves every block of the page.
    a = cv2.resize(conditioned, (24, 18), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    b = cv2.resize(_flatten_shadow(original), (24, 18), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    assert np.corrcoef(a, b)[0, 1] > 0.8

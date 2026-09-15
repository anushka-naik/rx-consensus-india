"""S0 -- image conditioning: shadow flattening, deskew, adaptive
binarization (spec Section 4, S0).

Deep OCR/HTR models (docTR, EasyOCR, TrOCR, VLMs) are trained on
natural-looking scanned/photographed documents, not hard-binarized ones --
feeding them a black/white image tends to hurt accuracy rather than help
it. So `condition_image` returns a shadow-flattened, deskewed grayscale
image by default (what the Phase 1 docTR baseline uses). `binarize` is
kept separate for classical engines (e.g. Tesseract, added in Phase 2)
that expect black/white input.

Perspective rectification (listed in the spec's S0) is deferred until we
have real photographed pages to develop and test it against -- contour-
based document-edge detection is unreliable to tune without them.
"""

import cv2
import numpy as np


def _flatten_shadow(gray: np.ndarray) -> np.ndarray:
    background = cv2.medianBlur(gray, 31)
    return cv2.divide(gray, background, scale=255)


def _deskew(gray: np.ndarray) -> np.ndarray:
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    coords = cv2.findNonZero(thresh)
    if coords is None:
        return gray

    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = 90 + angle
    if abs(angle) < 0.1:
        return gray

    h, w = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(
        gray, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def condition_image(image_path: str) -> np.ndarray:
    """Shadow-flatten and deskew a photographed page. Returns a grayscale
    image suitable for deep OCR/HTR models (not binarized)."""
    bgr = cv2.imread(image_path)
    if bgr is None:
        raise FileNotFoundError(f"could not read image: {image_path}")
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return _deskew(_flatten_shadow(gray))


def binarize(gray: np.ndarray) -> np.ndarray:
    """Adaptive binarization for classical engines that expect black/white
    input (e.g. Tesseract, Phase 2). Not used by the docTR baseline."""
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15
    )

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


MAX_SKEW_DEGREES = 15.0


def _rotate(gray: np.ndarray, angle: float, expand: bool) -> np.ndarray:
    h, w = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    if expand:
        # Grow the canvas so the rotated corners are not cropped off.
        cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
        nw, nh = int(round(h * sin + w * cos)), int(round(h * cos + w * sin))
        matrix[0, 2] += nw / 2 - w / 2
        matrix[1, 2] += nh / 2 - h / 2
        w, h = nw, nh
    return cv2.warpAffine(
        gray, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def _profile_score(ink: np.ndarray, angle: float) -> float:
    """How sharply text rows separate at this angle: variance of the
    horizontal ink profile. Lines of text aligned with the rows give tall,
    narrow peaks; skewed lines smear them out."""
    rows = _rotate(ink, angle, expand=False).sum(axis=1, dtype=np.float64)
    return float(np.var(rows))


def estimate_skew(gray: np.ndarray) -> float:
    """Small-angle skew of a page, in degrees (OpenCV sign: positive =
    counter-clockwise), found by searching the projection profile over
    +/-MAX_SKEW_DEGREES. Never proposes a 90-degree turn: page orientation
    is a different problem from skew."""
    scale = min(1.0, 900 / max(gray.shape[:2]))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    if cv2.countNonZero(ink) == 0:
        return 0.0
    best = max(np.arange(-MAX_SKEW_DEGREES, MAX_SKEW_DEGREES + 0.01, 0.5),
               key=lambda a: _profile_score(ink, a))
    fine = np.arange(best - 0.5, best + 0.51, 0.1)
    return float(round(max(fine, key=lambda a: _profile_score(ink, a)), 1))


def _deskew(gray: np.ndarray) -> np.ndarray:
    # (cv2.minAreaRect was used here before; since OpenCV 4.5 it reports
    # upright pages as 90 degrees, which turned pages sideways.)
    angle = estimate_skew(gray)
    if abs(angle) < 0.3:
        return gray
    return _rotate(gray, angle, expand=True)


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

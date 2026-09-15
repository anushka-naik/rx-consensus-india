"""Generates a synthetic printed-text placeholder page so the Phase 1
pipeline (S0 conditioning + docTR OCR) can be smoke-tested before real
photographed handwritten samples exist.

IMPORTANT: this is printed text, not handwriting. It only proves the
S0 -> S1 code path runs end to end -- it says nothing about OCR quality
on actual handwriting, which is the real target. Replace with a real
photographed page as soon as one exists.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_placeholder(out_path: str = "samples/placeholder_smoke_test.png") -> str:
    img = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(img)
    font = _load_font(28)
    lines = [
        "Patient: Test Patient   Age: 34",
        "Dx: Type 2 Diabetes Mellitus",
        "Rx: Metformin 500mg BD",
        "    Paracetamol 500mg PRN",
        "Vitals: BP 120/80  Pulse 78",
    ]
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 60

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


if __name__ == "__main__":
    path = make_placeholder()
    print(f"placeholder saved to {path}")

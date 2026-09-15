"""Phase 1 demo entry point: S0 conditioning + plain docTR OCR on one or
more photographed pages. See spec Section 5 (Phased Implementation).

Usage:
    PYTHONPATH=src python -m pipeline.run_phase1 samples/*.png --save-conditioned
"""

import argparse
from pathlib import Path

import cv2

from pipeline.conditioning import condition_image
from pipeline.ocr_baseline import run_ocr


def main():
    parser = argparse.ArgumentParser(description="Phase 1 OCR demo")
    parser.add_argument("images", nargs="+", help="Path(s) to photographed page images")
    parser.add_argument(
        "--save-conditioned",
        action="store_true",
        help="Save conditioned images to samples/conditioned/ for visual inspection",
    )
    args = parser.parse_args()

    for image_path in args.images:
        print(f"\n=== {image_path} ===")
        conditioned = condition_image(image_path)

        if args.save_conditioned:
            out_dir = Path("samples/conditioned")
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / Path(image_path).name
            cv2.imwrite(str(out_path), conditioned)
            print(f"conditioned image saved to {out_path}")

        result = run_ocr(conditioned)
        print(result["text"])


if __name__ == "__main__":
    main()

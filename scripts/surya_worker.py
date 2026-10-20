"""Long-running Surya OCR worker, run with .surya-env/bin/python.

Surya 0.6 needs an older transformers than the main app, so it lives in its
own environment. The API talks to this process over stdin/stdout: one JSON
request per line ({"image": "<path>"}), one JSON reply per line
({"lines": [...]} or {"error": "..."}). Models load once, on the first request.
"""

import json
import sys
import warnings

warnings.filterwarnings("ignore")

from PIL import Image  # noqa: E402
from surya.model.detection.model import load_model as load_det_model  # noqa: E402
from surya.model.detection.model import load_processor as load_det_processor  # noqa: E402
from surya.model.recognition.model import load_model as load_rec_model  # noqa: E402
from surya.model.recognition.processor import load_processor as load_rec_processor  # noqa: E402
from surya.ocr import run_ocr  # noqa: E402

LANGS = ["hi", "en"]


def main() -> None:
    protocol = sys.stdout
    sys.stdout = sys.stderr  # model loaders print progress; keep replies clean
    models = None
    for raw in sys.stdin:
        request = json.loads(raw)
        try:
            if models is None:
                models = (load_det_model(), load_det_processor(), load_rec_model(), load_rec_processor())
            image = Image.open(request["image"]).convert("RGB")
            result = run_ocr([image], [LANGS], *models)[0]
            reply = {
                "lines": [line.text for line in result.text_lines],
                "regions": [
                    {"bbox": [[float(x), float(y)] for x, y in line.polygon], "text": line.text,
                     "confidence": float(line.confidence or 0.0)}
                    for line in result.text_lines
                ],
            }
        except Exception as exc:  # reported to the API, which turns it into a block error
            reply = {"error": f"{type(exc).__name__}: {exc}"}
        protocol.write(json.dumps(reply, ensure_ascii=False) + "\n")
        protocol.flush()


if __name__ == "__main__":
    main()

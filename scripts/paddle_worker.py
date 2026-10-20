"""Persistent isolated PaddleOCR worker; stdin/stdout carry JSON only."""
import json
import os
import sys

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")


def main():
    protocol = sys.stdout
    sys.stdout = sys.stderr
    from paddleocr import PaddleOCR

    engine = None
    for raw in sys.stdin:
        try:
            request = json.loads(raw)
            if engine is None:
                engine = PaddleOCR(
                    text_recognition_model_name="devanagari_PP-OCRv5_mobile_rec",
                    use_doc_orientation_classify=False,
                    use_doc_unwarping=False,
                    use_textline_orientation=False,
                )
            results = engine.predict(request["image"])
            regions = [
                {"bbox": [[float(x), float(y)] for x, y in polygon], "text": text, "confidence": float(score)}
                for page in results
                for polygon, text, score in zip(page["rec_polys"], page["rec_texts"], page["rec_scores"])
            ]
            reply = {"text": "\n".join(region["text"] for region in regions), "export": None, "regions": regions}
        except Exception as exc:
            reply = {"error": f"{type(exc).__name__}: {exc}"}
        protocol.write(json.dumps(reply, ensure_ascii=False) + "\n")
        protocol.flush()


if __name__ == "__main__":
    main()

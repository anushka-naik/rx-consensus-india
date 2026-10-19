from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_list_blocks_returns_full_dag_shape():
    response = client.get("/api/blocks")
    assert response.status_code == 200
    blocks = {b["id"]: b for b in response.json()}

    assert set(blocks) == {
        "condition",
        "ocr_doctr",
        "ocr_easyocr_hindi",
        "extract_medgemma_text_doctr",
        "extract_medgemma_text_easyocr",
        "extract_medgemma_image",
        "extract_qwen_image",
        "extract_internvl3_image",
        "translate_text_doctr",
        "translate_text_easyocr",
        "translate_medgemma_image",
        "translate_qwen_image",
        "translate_internvl3_image",
        "agreement",
    }
    assert blocks["condition"]["depends_on"] == []
    assert blocks["ocr_doctr"]["depends_on"] == ["condition"]
    assert blocks["ocr_doctr"]["slot"] == "ocr"
    assert blocks["extract_medgemma_text_doctr"]["depends_on"] == ["ocr_doctr"]
    assert blocks["extract_medgemma_image"]["depends_on"] == ["condition"]
    assert blocks["agreement"]["kind"] == "agree"
    assert blocks["translate_medgemma_image"]["depends_on"] == ["extract_medgemma_image"]
    assert blocks["extract_qwen_image"]["depends_on"] == ["condition"]
    assert blocks["extract_internvl3_image"]["short_label"] == "InternVL3"
    assert blocks["translate_qwen_image"]["depends_on"] == ["extract_qwen_image"]
    assert blocks["agreement"]["depends_on"] == [
        "translate_text_doctr",
        "translate_text_easyocr",
        "translate_medgemma_image",
        "translate_qwen_image",
        "translate_internvl3_image",
    ]

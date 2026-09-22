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
    }
    assert blocks["condition"]["depends_on"] == []
    assert blocks["ocr_doctr"]["depends_on"] == ["condition"]
    assert blocks["ocr_doctr"]["slot"] == "ocr"
    assert blocks["extract_medgemma_text_doctr"]["depends_on"] == ["ocr_doctr"]
    assert blocks["extract_medgemma_image"]["depends_on"] == ["condition"]

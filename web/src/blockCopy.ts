import type { BlockMeta } from "./api";

/**
 * Reader-facing names for each pipeline block: what it does, in plain
 * terms, with the engine named in the caption. Falls back to the
 * backend label for blocks not listed here.
 */
const COPY: Record<string, { title: string; caption: string }> = {
  condition: { title: "Image conditioning", caption: "Deskew and flatten shadows" },
  ocr_doctr: { title: "Latin-script OCR", caption: "docTR" },
  ocr_easyocr_hindi: { title: "Devanagari OCR", caption: "EasyOCR, Hindi model" },
  ocr_paddle_devanagari: { title: "Devanagari OCR (PaddleOCR)", caption: "PaddleOCR text detection and PP-OCRv5 Devanagari reader" },
  ocr_surya_devanagari: { title: "Devanagari OCR (Surya)", caption: "Surya text detection and recognition, Hindi and English" },
  extract_medgemma_text_paddle: { title: "Extract from PaddleOCR text", caption: "MedGemma reads the PaddleOCR output" },
  extract_medgemma_text_surya: { title: "Extract from Surya text", caption: "MedGemma reads the Surya output" },
  translate_text_paddle: { title: "Translate to English", caption: "PaddleOCR text extraction" },
  translate_text_surya: { title: "Translate to English", caption: "Surya text extraction" },
  extract_medgemma_text_doctr: { title: "Extract from Latin text", caption: "MedGemma reads the docTR output" },
  extract_medgemma_text_easyocr: { title: "Extract from Devanagari text", caption: "MedGemma reads the EasyOCR output" },
  extract_medgemma_image: { title: "Extract from page image", caption: "MedGemma reads the photo, no OCR" },
  extract_qwen_image: { title: "Extract from page image (Qwen)", caption: "Qwen2.5-VL reads the photo, keeps the original script" },
  translate_text_doctr: { title: "Translate to English", caption: "Latin-text extraction" },
  translate_text_easyocr: { title: "Translate to English", caption: "Devanagari-text extraction" },
  translate_medgemma_image: { title: "Translate to English", caption: "MedGemma page-image extraction" },
  translate_qwen_image: { title: "Translate to English (Sarvam)", caption: "Sarvam-Translate, one string at a time" },
  agreement: { title: "Field agreement", caption: "Votes across the enabled extractions" },
};

export function blockCopy(block: BlockMeta): { title: string; caption: string | null } {
  return COPY[block.id] ?? { title: block.label, caption: null };
}

/** Column and row label for an extraction source; the backend supplies it. */
export function sourceLabel(id: string, blocks: BlockMeta[]): string {
  return blocks.find((b) => b.id === id)?.short_label ?? id;
}

/** Graph columns, left to right; each is one stage of the pipeline. */
export const STAGES: { kind: BlockMeta["kind"]; label: string }[] = [
  { kind: "condition", label: "Image preparation" },
  { kind: "ocr", label: "Text recognition" },
  { kind: "extract", label: "Field extraction" },
  { kind: "translate", label: "Translation" },
  { kind: "agree", label: "Consensus" },
];

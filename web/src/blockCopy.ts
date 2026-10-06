import type { BlockMeta } from "./api";

/**
 * Reader-facing names for each pipeline block: what it does, in plain
 * terms, with the engine named in the caption. Falls back to the
 * backend label for blocks not listed here.
 */
const COPY: Record<string, { title: string; caption: string }> = {
  condition: { title: "Image conditioning", caption: "Deskew, flatten shadows, binarize" },
  ocr_doctr: { title: "Latin-script OCR", caption: "docTR" },
  ocr_easyocr_hindi: { title: "Devanagari OCR", caption: "EasyOCR, Hindi model" },
  extract_medgemma_text_doctr: { title: "Extract from Latin text", caption: "MedGemma reads the docTR output" },
  extract_medgemma_text_easyocr: { title: "Extract from Devanagari text", caption: "MedGemma reads the EasyOCR output" },
  extract_medgemma_image: { title: "Extract from page image", caption: "MedGemma reads the photo, no OCR" },
  translate_text_doctr: { title: "Translate to English", caption: "Latin-text extraction" },
  translate_text_easyocr: { title: "Translate to English", caption: "Devanagari-text extraction" },
  translate_image: { title: "Translate to English", caption: "Page-image extraction" },
  agreement: { title: "Field agreement", caption: "Votes across the three extractions" },
};

export function blockCopy(block: BlockMeta): { title: string; caption: string | null } {
  return COPY[block.id] ?? { title: block.label, caption: null };
}

/** Short names for the three extraction paths, used as table columns. */
export const SOURCE_NAMES: Record<string, string> = {
  extract_medgemma_text_doctr: "Latin OCR",
  extract_medgemma_text_easyocr: "Devanagari OCR",
  extract_medgemma_image: "Page image",
};

/** Graph columns, left to right; each is one stage of the pipeline. */
export const STAGES: { kind: BlockMeta["kind"]; label: string }[] = [
  { kind: "condition", label: "Image preparation" },
  { kind: "ocr", label: "Text recognition" },
  { kind: "extract", label: "Field extraction" },
  { kind: "translate", label: "Translation" },
  { kind: "agree", label: "Consensus" },
];

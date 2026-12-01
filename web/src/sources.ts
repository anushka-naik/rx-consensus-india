import type { BlockMeta } from './api';

/**
 * A "source" is one complete reading path through the pipeline that ends in
 * a set of extracted fields: an optional OCR step, an extractor, and a
 * translator. Each source casts one vote per field in the agreement step.
 */
export interface Source {
  /** The extraction block id; this is the id the agreement step reports. */
  id: string;
  label: string;
  kind: 'photo' | 'text';
  recognizer: string;
  extractor: string;
  translator: string;
  ocrId: string | null;
  translateId: string | null;
  /** Every block that must be enabled for this path to run. */
  blockIds: string[];
}

const RECOGNIZER: Record<string, string> = {
  ocr_doctr: 'docTR (Latin)',
  ocr_easyocr_hindi: 'EasyOCR (Hindi)',
  ocr_paddle_devanagari: 'PaddleOCR (Devanagari)',
  ocr_surya_devanagari: 'Surya (Hindi + English)',
};

function extractorName(id: string): string {
  if (id.includes('qwen')) return 'Qwen2.5-VL';
  if (id.includes('medgemma')) return 'MedGemma';
  return id;
}

function translatorName(id: string | null): string {
  if (!id) return '—';
  return id.includes('qwen') ? 'Sarvam-Translate' : 'MedGemma';
}

export function sourcesFrom(blocks: BlockMeta[]): Source[] {
  return blocks.filter(b => b.kind === 'extract').map(extract => {
    const ocr = blocks.find(b => b.kind === 'ocr' && extract.depends_on.includes(b.id)) ?? null;
    const translate = blocks.find(b => b.kind === 'translate' && b.depends_on.includes(extract.id)) ?? null;
    return {
      id: extract.id,
      label: extract.short_label ?? extract.label,
      kind: ocr ? 'text' : 'photo',
      recognizer: ocr ? RECOGNIZER[ocr.id] ?? ocr.label : 'None — reads the image',
      extractor: extractorName(extract.id),
      translator: translatorName(translate?.id ?? null),
      ocrId: ocr?.id ?? null,
      translateId: translate?.id ?? null,
      blockIds: [...(ocr ? [ocr.id] : []), extract.id, ...(translate ? [translate.id] : [])],
    } satisfies Source;
  });
}

export function sourceEnabled(source: Source, enabled: Set<string>): boolean {
  return source.blockIds.every(id => enabled.has(id));
}

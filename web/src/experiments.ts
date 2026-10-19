import type { AgreementOutput, AgreementRow, OutputConfig, FailureDetails } from './api';
import type { GraphState } from './PipelineGraph';

export interface Perturbation { blur: number; shadow: number; rotation: number; quality: number; occlusion: number }
export const CLEAN: Perturbation = { blur: 0, shadow: 0, rotation: 0, quality: 100, occlusion: 0 };
export const isDegraded = (p: Perturbation) => Object.keys(CLEAN).some(k => p[k as keyof Perturbation] !== CLEAN[k as keyof Perturbation]);
export interface Review { decision: 'correct' | 'incorrect' | 'corrected'; value: string; at: string; original: string | null }
export interface Experiment {
  id: string; page: string; outputConfig?: OutputConfig; outputs?: Record<string, unknown>; startedAt: string; seconds: number; settings: Perturbation;
  enabled: string[]; extractions: Record<string, unknown>; failures: Record<string, string>; failureDetails?: Record<string, FailureDetails>; cached: number; completed: number; errors: number;
  agreement: AgreementOutput | null; reviews: Record<string, Review>; reviewEvents: { field: string; review: Review }[]; retryOf?: string; retryField?: string; retryRegion?: Region;
}
export function agreementFrom(state: GraphState): AgreementOutput | null {
  const out = state.output.agreement as AgreementOutput | undefined;
  return out && Array.isArray(out.rows) ? out : null;
}
export const candidate = (row: AgreementRow) => row.consensus ?? Object.values(row.values).find(v => v !== null) ?? '';
export const score = (row: AgreementRow) => 1 - row.entropy;
export const accepts = (row: AgreementRow, threshold: number) => row.consensus !== null && score(row) >= threshold;

export function downloadJSON(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const a = document.createElement('a'); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export async function loadImage(src: string): Promise<HTMLImageElement> {
  const image = new Image(); image.src = src;
  await image.decode(); return image;
}
export async function transformImage(src: string, p: Perturbation): Promise<Blob> {
  const image = await loadImage(src);
  const canvas = document.createElement('canvas');
  const angle = p.rotation * Math.PI / 180;
  // Expand the canvas so rotation doesn't silently crop off content.
  canvas.width = Math.ceil(Math.abs(image.width * Math.cos(angle)) + Math.abs(image.height * Math.sin(angle)));
  canvas.height = Math.ceil(Math.abs(image.width * Math.sin(angle)) + Math.abs(image.height * Math.cos(angle)));
  const ctx = canvas.getContext('2d'); if (!ctx) throw new Error('Image editing is unavailable in this browser.');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.save(); ctx.translate(canvas.width / 2, canvas.height / 2); ctx.rotate(angle);
  ctx.filter = `blur(${p.blur}px)`; ctx.drawImage(image, -image.width / 2, -image.height / 2); ctx.restore();
  if (p.shadow) {
    const gradient = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
    gradient.addColorStop(0, `rgba(0,0,0,${p.shadow / 100 * .85})`); gradient.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = gradient; ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  if (p.occlusion) {
    const h = canvas.height * p.occlusion / 100;
    ctx.fillStyle = '#d9dce2'; ctx.fillRect(0, (canvas.height - h) / 2, canvas.width, h);
  }
  return new Promise((resolve, reject) => canvas.toBlob(b => b ? resolve(b) : reject(new Error('Could not encode image.')), 'image/jpeg', p.quality / 100));
}
export interface Region { x: number; y: number; w: number; h: number }
export async function cropImage(src: string, r: Region): Promise<Blob> {
  const image = await loadImage(src); const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(r.w * image.width * 2));
  canvas.height = Math.max(1, Math.round(r.h * image.height * 2));
  const ctx = canvas.getContext('2d'); if (!ctx) throw new Error('Image editing is unavailable.');
  ctx.drawImage(image, r.x * image.width, r.y * image.height, r.w * image.width, r.h * image.height, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) => canvas.toBlob(b => b ? resolve(b) : reject(new Error('Could not crop image.')), 'image/png'));
}

export interface EvidenceBox extends Region { text: string }
export function evidenceBoxes(state: GraphState, source: string): EvidenceBox[] {
  const output = state.output[source] as { export?: { pages?: { blocks: { lines: { words: { value: string; geometry: number[][] }[] }[] }[] }[] }; regions?: { text: string; bbox: number[][] }[]; dimensions?: number[] } | undefined;
  const boxes: EvidenceBox[] = [];
  for (const page of output?.export?.pages ?? []) for (const block of page.blocks) for (const line of block.lines) for (const word of line.words) {
    const [a, b] = word.geometry;
    if (a && b) boxes.push({ text: word.value, x: a[0], y: a[1], w: b[0] - a[0], h: b[1] - a[1] });
  }
  const dims = output?.dimensions;
  if (dims) for (const region of output?.regions ?? []) {
    const xs = region.bbox.map(p => p[0] / dims[1]), ys = region.bbox.map(p => p[1] / dims[0]);
    boxes.push({ text: region.text, x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) });
  }
  return boxes;
}
export function matchesEvidence(text: string, row: AgreementRow | undefined) {
  if (!row) return false;
  const norm = (s: string) => s.toLocaleLowerCase().replace(/[^\p{L}\p{N}\p{M}]/gu, '');
  const t = norm(text);
  return t.length > 1 && Object.values(row.values).some(value => value && norm(value).includes(t));
}

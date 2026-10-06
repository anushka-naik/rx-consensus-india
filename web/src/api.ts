export interface BlockMeta {
  id: string;
  kind: "condition" | "ocr" | "extract" | "translate" | "agree";
  label: string;
  depends_on: string[];
  slot: string | null;
}

export type BlockStatus = "idle" | "running" | "done" | "error" | "skipped";

export interface RunEvent {
  block_id?: string;
  status: BlockStatus | "complete";
  output?: unknown;
  error?: string;
  reason?: string;
  cached?: boolean;
}

export interface SampleMeta {
  name: string;
  cached_blocks: number;
  total_blocks: number;
}

export type AgreementLevel = "agree" | "majority" | "conflict";

export interface AgreementRow {
  field: string;
  values: Record<string, string | null>;
  in_consensus: Record<string, boolean>;
  consensus: string | null;
  support: number;
  n: number;
  level: AgreementLevel;
  entropy: number;
}

export interface AgreementOutput {
  sources: string[];
  excluded: Record<string, string>;
  rows: AgreementRow[];
  note?: string;
  summary: AgreementSummary;
  /** Same comparison on the untranslated extractions. */
  before_translation?: AgreementSummary;
  /** Per source: whether its fields were actually translated (vs. already English / failed). */
  translated?: Record<string, boolean>;
}

export interface AgreementSummary {
  agree: number;
  majority: number;
  conflict: number;
  agreement_rate: number | null;
}

export interface TranslateOutput {
  fields: unknown;
  original_fields: unknown;
  translated: boolean;
  translation_error?: string;
}

/** Either an uploaded file or a named sample from samples/demo/. */
export type RunInput = { file: File } | { sample: string };

const API_BASE = "/api";

export async function fetchBlocks(): Promise<BlockMeta[]> {
  const res = await fetch(`${API_BASE}/blocks`);
  if (!res.ok) throw new Error(`failed to fetch blocks: ${res.status}`);
  return res.json();
}

export async function fetchSamples(): Promise<SampleMeta[]> {
  const res = await fetch(`${API_BASE}/samples`);
  if (!res.ok) throw new Error(`failed to fetch samples: ${res.status}`);
  return res.json();
}

export async function startRun(
  input: RunInput,
  enabledBlocks: string[],
  useCache: boolean
): Promise<string> {
  const form = new FormData();
  if ("file" in input) form.append("image", input.file);
  else form.append("sample", input.sample);
  form.append("enabled_blocks", JSON.stringify(enabledBlocks));
  form.append("use_cache", String(useCache));
  const res = await fetch(`${API_BASE}/pipeline/run`, { method: "POST", body: form });
  if (!res.ok) throw new Error(`failed to start run: ${res.status}`);
  const data = await res.json();
  return data.run_id as string;
}

export function streamEvents(
  runId: string,
  onEvent: (event: RunEvent) => void,
  onError: () => void
): EventSource {
  const source = new EventSource(`${API_BASE}/pipeline/run/${runId}/events`);
  source.onmessage = (msg) => {
    const event = JSON.parse(msg.data) as RunEvent;
    onEvent(event);
    if (event.status === "complete") source.close();
  };
  source.onerror = () => onError();
  return source;
}

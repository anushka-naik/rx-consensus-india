export interface BlockMeta {
  id: string;
  kind: "condition" | "ocr" | "extract" | "translate" | "agree";
  label: string;
  depends_on: string[];
  slot: string | null;
  short_label: string | null;
}

export type BlockStatus = "idle" | "running" | "done" | "error" | "skipped";

export interface InferenceAttempt {
  model: string; attempt: number; sampling: Record<string, number>; outcome: string;
}
export interface FailureDetails {
  code: string; partialOutput: string; inference: InferenceAttempt[];
}
export interface RunEvent {
  block_id?: string;
  status: BlockStatus | "complete";
  output?: unknown;
  error?: string;
  reason?: string;
  cached?: boolean;
  detail?: string;
  error_code?: string;
  partial_output?: string;
  inference?: InferenceAttempt[];
}

export interface SampleMeta {
  name: string;
  cached_blocks: number;
  total_blocks: number;
  has_truth?: boolean;
  scenario?: string | null;
}

// ---- Analysis against answer keys (api/benchmark.py, pipeline/evaluation.py)
export type ItemStatus = 'correct' | 'wrong' | 'missed';
export interface ScoredItem { field: string; truth: unknown; predicted: unknown; status: ItemStatus }
export interface RecordScore {
  items: ScoredItem[]; extras: { field: string; predicted: string }[];
  correct: number; wrong: number; missed: number; extra: number; total: number; accuracy: number | null;
}
export interface LevelScore { fields: number; decided: number; correct: number }
export interface JudgedRow { field: string; level: AgreementLevel; support: number; n: number; entropy: number; consensus: string | null; correct: boolean | null }
export interface Pairwise { sources: string[]; pairs: { a: string; b: string; compared: number; agree: number; rate: number | null }[] }
export interface Evaluation { readers: Record<string, RecordScore>; consensus: RecordScore; present_consensus: RecordScore; rows: JudgedRow[]; by_level: Record<AgreementLevel, LevelScore> }
export interface RunAnalysis { pairwise: Pairwise; evaluation: Evaluation | null; truth: Record<string, unknown> | null }
type Totals = { correct: number; total: number; extra: number; wrong: number; missed: number; accuracy: number | null };
export interface Benchmark {
  samples: { name: string; scenario: string | null; summary: AgreementSummary;
    consensus: { correct: number; total: number; extra: number; accuracy: number | null };
    readers: Record<string, { correct: number; total: number; extra: number; accuracy: number | null }> }[];
  incomplete: Record<string, string[]>;
  readers: Record<string, Totals>; consensus: Totals; present_consensus: Totals;
  by_level: Record<AgreementLevel, LevelScore>; pairwise: Pairwise;
  rows: { sample: string; field: string; level: AgreementLevel; score: number; correct: boolean | null }[];
}

export async function fetchAnalysis(records: Record<string, unknown>, rows: AgreementRow[], sample: string | null): Promise<RunAnalysis> {
  const res = await fetch(`/api/analysis`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ records, rows, sample }) });
  if (!res.ok) throw new Error(`analysis failed: ${res.status}`);
  return res.json();
}
export async function fetchBenchmark(): Promise<Benchmark> {
  const res = await fetch(`/api/benchmark`);
  if (!res.ok) throw new Error(`benchmark failed: ${res.status}`);
  return res.json();
}

export type AgreementLevel = "agree" | "majority" | "conflict";

export interface OcrRegion {
  bbox: [number, number][];
  text: string;
  confidence: number;
}

export interface Diagnosis {
  cause: string;
  label: string;
  explanation: string;
  detail: string;
  outlier: string | null;
}

export interface AgreementRow {
  field: string;
  values: Record<string, string | null>;
  in_consensus: Record<string, boolean>;
  consensus: string | null;
  support: number;
  n: number;
  level: AgreementLevel;
  entropy: number;
  /** The vote as cast by the backend: which sources fell into which cluster.
   *  Missing on results cached before this was added. */
  clusters?: { value: string; sources: string[] }[];
  absent?: string[];
  diagnosis?: Diagnosis;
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
  /** Number of disagreeing fields per cause (see conflict_diagnosis.py). */
  diagnosis_summary?: Record<string, number>;
  /** Clinical plausibility flags on the consensus record (safety_checks.py). */
  safety?: SafetyFlag[];
  /** The same checks on each reader's own record. */
  safety_by_reader?: Record<string, SafetyFlag[]>;
}

export interface SafetyFlag {
  kind: 'weekly_drug_daily' | 'microgram_unit' | 'over_max_dose' | 'allergy_conflict';
  severity: 'critical' | 'warning';
  fields: string[];
  message: string;
}

export interface AgreementSummary {
  agree: number;
  majority: number;
  conflict: number;
  agreement_rate: number | null;
}

export interface LexiconMatch {
  read_as: string;
  matched: string | null;
  score: number | null;
  /** False when the match was too weak to replace the name read from the page. */
  applied?: boolean;
}

export interface TranslateOutput {
  fields: unknown;
  original_fields: unknown;
  translated: boolean;
  translation_error?: string;
  lexicon?: LexiconMatch[];
}

export interface OutputConfig { structured: boolean; template: Record<string, unknown> | null }
export interface OutputPreset { id: string; label: string; template: Record<string, unknown> }
export interface OutputOptions { presets: OutputPreset[]; default_template: Record<string, unknown> }
export async function fetchOutputOptions(): Promise<OutputOptions> {
  const response = await fetch(`${API_BASE}/output-options`);
  if (!response.ok) throw new Error('Could not load output templates. Restart the API server and reload.');
  return response.json();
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
  useCache: boolean,
  outputConfig?: OutputConfig
): Promise<string> {
  const form = new FormData();
  if ("file" in input) form.append("image", input.file);
  else form.append("sample", input.sample);
  form.append("enabled_blocks", JSON.stringify(enabledBlocks));
  form.append("use_cache", String(useCache));
  if (outputConfig) {
    form.append("structured_output", String(outputConfig.structured));
    if (outputConfig.structured) form.append("output_template", JSON.stringify(outputConfig.template));
  }
  const res = await fetch(`${API_BASE}/pipeline/run`, { method: "POST", body: form });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `failed to start run: ${res.status}`);
  }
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

// ---------------------------------------------------------------------------
// Public-data benchmark: handwritten Hindi words (scripts/run_hindi_hw_benchmark.py)

export interface RateCI { k: number; n: number; rate: number | null; ci: [number, number] | null }
export interface WordReaderStats {
  word_accuracy: RateCI; cer: { mean: number | null; ci: [number, number] | null };
  answered: number; median_seconds: number | null;
}
export interface WordSelective { coverage: number | null; accepted: number; selective_accuracy: RateCI; accuracy_over_all: RateCI }
export interface HindiHWResult {
  dataset: { name: string; citation: string; url: string; copy: string; task: string;
    sample: { seed: number; dev: number; test: number; dev_split: string; test_split: string; test_split_size: number; dev_split_size: number } };
  readers: Record<string, string>;
  excluded: Record<string, string>;
  best_reader_on_dev: string;
  dev_word_accuracy: Record<string, number | null>;
  generated: string;
  failed?: { dev: string[]; test: string[]; note: string };
  lexicon?: { best_reader_on_dev: string; dev_word_accuracy: Record<string, number | null>;
    vocabulary: { dev: number; test: number }; test: HindiHWTest };
  test: HindiHWTest;
}
export interface HindiHWTest {
    n: number;
    readers: Record<string, WordReaderStats>;
    consensus: WordSelective; present_consensus: WordSelective;
    fallback: { reader: string; word_accuracy: RateCI; flagged_for_review: number;
      mcnemar: { combo_only: number; reader_only: number; p: number } } | null;
    oracle_any_reader: RateCI;
    by_level: Record<'agree' | 'majority' | 'conflict', { items: number; decided: number; correct: number }>;
    curve: { tau: number; coverage: number; accepted: number; correct: number; accuracy: number | null }[];
    pairwise: { a: string; b: string; compared: number; agree: number; rate: number | null }[];
    examples: { id: string; truth: string; preds: Record<string, string | null>; level: AgreementLevel; consensus: string | null; consensus_correct: boolean | null }[];
}

export async function fetchHindiHW(): Promise<HindiHWResult | null> {
  const res = await fetch(`/api/benchmarks/hindi-hw`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Hindi benchmark failed: ${res.status}`);
  return res.json();
}

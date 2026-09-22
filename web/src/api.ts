export interface BlockMeta {
  id: string;
  kind: "condition" | "ocr" | "extract";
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
}

const API_BASE = "/api";

export async function fetchBlocks(): Promise<BlockMeta[]> {
  const res = await fetch(`${API_BASE}/blocks`);
  if (!res.ok) throw new Error(`failed to fetch blocks: ${res.status}`);
  return res.json();
}

export async function startRun(image: File, enabledBlocks: string[]): Promise<string> {
  const form = new FormData();
  form.append("image", image);
  form.append("enabled_blocks", JSON.stringify(enabledBlocks));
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

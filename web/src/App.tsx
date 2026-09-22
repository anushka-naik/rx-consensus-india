import { useEffect, useMemo, useState } from "react";
import { fetchBlocks, startRun, streamEvents, type BlockMeta, type RunEvent } from "./api";
import { PipelineGraph, computeEnabledBlocks, type GraphState } from "./PipelineGraph";
import { OutputPanel } from "./OutputPanel";

const EMPTY_GRAPH_STATE: GraphState = { status: {}, output: {}, error: {} };

export default function App() {
  const [blocks, setBlocks] = useState<BlockMeta[]>([]);
  const [selectedVariant, setSelectedVariant] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [graphState, setGraphState] = useState<GraphState>(EMPTY_GRAPH_STATE);
  const [running, setRunning] = useState(false);
  const [runId, setRunId] = useState<string | null>(null);
  const [selectedBlockId, setSelectedBlockId] = useState<string | null>(null);

  useEffect(() => {
    fetchBlocks()
      .then((fetched) => {
        setBlocks(fetched);
        const defaults: Record<string, string> = {};
        for (const b of fetched) {
          if (b.slot && !(b.slot in defaults)) defaults[b.slot] = b.id;
        }
        setSelectedVariant(defaults);
      })
      .catch((e) => setError(String(e)));
  }, []);

  const enabledBlocks = useMemo(
    () => computeEnabledBlocks(blocks, selectedVariant),
    [blocks, selectedVariant]
  );

  function applyEvent(event: RunEvent) {
    if (event.status === "complete") {
      setRunning(false);
      return;
    }
    if (!event.block_id) return;
    setGraphState((prev) => ({
      status: { ...prev.status, [event.block_id!]: event.status as GraphState["status"][string] },
      output:
        event.output !== undefined
          ? { ...prev.output, [event.block_id!]: event.output }
          : prev.output,
      error: event.error ? { ...prev.error, [event.block_id!]: event.error } : prev.error,
    }));
  }

  function reconnect() {
    if (!runId) return;
    streamEvents(runId, applyEvent, () => setError("Lost connection to run events"));
  }

  async function handleRun() {
    if (!file) return;
    setError(null);
    setGraphState(EMPTY_GRAPH_STATE);
    setRunning(true);
    try {
      const id = await startRun(file, enabledBlocks);
      setRunId(id);
      streamEvents(id, applyEvent, () => setError("Lost connection to run events"));
    } catch (e) {
      setError(String(e));
      setRunning(false);
    }
  }

  if (error)
    return (
      <div>
        {error} {runId && <button onClick={reconnect}>Reconnect</button>}
      </div>
    );
  if (blocks.length === 0) return <div>Loading pipeline…</div>;

  return (
    <div>
      <h1>Phase 1 pipeline demo</h1>
      <input
        type="file"
        accept="image/png,image/jpeg"
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
      />
      <button onClick={handleRun} disabled={!file || running}>
        {running ? "Running…" : "Run"}
      </button>
      <PipelineGraph
        blocks={blocks}
        selectedVariant={selectedVariant}
        onSelectVariant={(slot, blockId) =>
          setSelectedVariant((prev) => ({ ...prev, [slot]: blockId }))
        }
        graphState={graphState}
        onNodeClick={setSelectedBlockId}
      />
      <OutputPanel
        block={blocks.find((b) => b.id === selectedBlockId) ?? null}
        graphState={graphState}
        onClose={() => setSelectedBlockId(null)}
      />
    </div>
  );
}

import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { fetchBlocks, startRun, streamEvents, type BlockMeta, type RunEvent } from "./api";
import { PipelineGraph, computeEnabledBlocks, type GraphState } from "./PipelineGraph";
import { OutputPanel } from "./OutputPanel";
import { colors, fonts } from "./theme";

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

  if (error) {
    return (
      <div style={statusScreenStyle}>
        <p style={{ margin: 0, fontSize: 13, color: colors.status.error }}>{error}</p>
        {runId && (
          <button onClick={reconnect} style={{ ...runButtonStyle(false, false), marginTop: 12 }}>
            Reconnect
          </button>
        )}
      </div>
    );
  }
  if (blocks.length === 0) {
    return (
      <div style={statusScreenStyle}>
        <p style={{ margin: 0, fontSize: 13, color: colors.textMuted }}>Loading pipeline…</p>
      </div>
    );
  }

  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column", background: colors.canvas }}>
      <header
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "14px 20px",
          borderBottom: `1px solid ${colors.border}`,
          flexShrink: 0,
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 16, fontWeight: 600, color: colors.text, fontFamily: fonts.sans }}>
            Phase 1 pipeline demo
          </h1>
          <p style={{ margin: "2px 0 0", fontSize: 12, color: colors.textMuted }}>
            {enabledBlocks.length > 0 ? enabledBlocks.join(", ") : "no blocks enabled"}
          </p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <input
            type="file"
            accept="image/png,image/jpeg"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            style={{ fontSize: 12, color: colors.textMuted, fontFamily: fonts.sans }}
          />
          <button onClick={handleRun} disabled={!file || running} style={runButtonStyle(running, !file)}>
            {running ? "Running…" : "Run"}
          </button>
        </div>
      </header>

      <main style={{ flex: 1, minHeight: 0 }}>
        <PipelineGraph
          blocks={blocks}
          selectedVariant={selectedVariant}
          onSelectVariant={(slot, blockId) =>
            setSelectedVariant((prev) => ({ ...prev, [slot]: blockId }))
          }
          graphState={graphState}
          onNodeClick={setSelectedBlockId}
        />
      </main>

      <OutputPanel
        block={blocks.find((b) => b.id === selectedBlockId) ?? null}
        graphState={graphState}
        onClose={() => setSelectedBlockId(null)}
      />
    </div>
  );
}

const statusScreenStyle: CSSProperties = {
  height: "100vh",
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "center",
  background: colors.canvas,
  fontFamily: fonts.sans,
};

function runButtonStyle(running: boolean, disabled: boolean): CSSProperties {
  return {
    fontFamily: fonts.sans,
    fontSize: 13,
    fontWeight: 600,
    color: disabled ? colors.textMuted : colors.canvas,
    background: disabled ? colors.surfaceRaised : running ? colors.status.running : colors.accent,
    border: "none",
    borderRadius: 5,
    padding: "7px 16px",
    cursor: disabled ? "not-allowed" : "pointer",
  };
}

import { useEffect, useState, type CSSProperties } from "react";
import {
  fetchBlocks,
  fetchSamples,
  startRun,
  streamEvents,
  type BlockMeta,
  type RunEvent,
  type RunInput,
  type SampleMeta,
} from "./api";
import { PipelineGraph, defaultEnabledBlocks, type GraphState } from "./PipelineGraph";
import { OutputPanel } from "./OutputPanel";
import { colors, fonts } from "./theme";

const EMPTY_GRAPH_STATE: GraphState = { status: {}, output: {}, error: {}, cached: {} };

export default function App() {
  const [blocks, setBlocks] = useState<BlockMeta[]>([]);
  const [enabledBlocks, setEnabledBlocks] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [samples, setSamples] = useState<SampleMeta[]>([]);
  const [sample, setSample] = useState<string | null>(null);
  const [useCache, setUseCache] = useState(true);
  const [graphState, setGraphState] = useState<GraphState>(EMPTY_GRAPH_STATE);
  const [running, setRunning] = useState(false);
  const [runId, setRunId] = useState<string | null>(null);
  const [selectedBlockId, setSelectedBlockId] = useState<string | null>(null);

  useEffect(() => {
    fetchBlocks()
      .then((fetched) => {
        setBlocks(fetched);
        setEnabledBlocks(defaultEnabledBlocks(fetched));
      })
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (running) return;
    fetchSamples()
      .then((fetched) => {
        setSamples(fetched);
        setSample((prev) => prev ?? (fetched.length > 0 ? fetched[0].name : null));
      })
      .catch(() => setSamples([]));
  }, [running]);

  function toggleBlock(blockId: string) {
    setEnabledBlocks((prev) => {
      const next = new Set(prev);
      if (next.has(blockId)) next.delete(blockId);
      else next.add(blockId);
      return next;
    });
  }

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
      cached:
        event.cached !== undefined
          ? { ...prev.cached, [event.block_id!]: event.cached }
          : prev.cached,
    }));
  }

  function reconnect() {
    if (!runId) return;
    streamEvents(runId, applyEvent, () => setError("Lost connection to run events"));
  }

  const runInput: RunInput | null = file ? { file } : sample ? { sample } : null;

  async function handleRun() {
    if (!runInput) return;
    setError(null);
    setGraphState(EMPTY_GRAPH_STATE);
    setRunning(true);
    try {
      const id = await startRun(runInput, [...enabledBlocks], useCache);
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
        <p style={{ margin: 0, fontSize: 14, fontWeight: 600, color: colors.status.error }}>{error}</p>
        <p style={{ margin: "6px 0 0", fontSize: 13, color: colors.textMuted }}>
          Check that the API server is running on port 8000, then reload the page.
        </p>
        {runId && (
          <button onClick={reconnect} style={{ ...runButtonStyle(false, false), marginTop: 16 }}>
            Reconnect to run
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
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 16,
          padding: "18px 24px",
          background: colors.surface,
          borderBottom: `1px solid ${colors.border}`,
          flexShrink: 0,
        }}
      >
        <div style={{ maxWidth: 620 }}>
          <h1
            style={{
              margin: 0,
              fontSize: 19,
              fontWeight: 700,
              letterSpacing: "-0.01em",
              color: colors.text,
              fontFamily: fonts.sans,
            }}
          >
            Structured extraction from handwritten prescriptions
          </h1>
          <p style={{ margin: "4px 0 0", fontSize: 13, lineHeight: 1.5, color: colors.textMuted }}>
            Each page is read three independent ways and compared field by field. Fields where the
            readings agree are more likely to be correct; disagreements are flagged for review.
          </p>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
          {samples.length > 0 && (
            <label style={fieldLabelStyle}>
              Page
              <select
                value={file ? "" : sample ?? ""}
                onChange={(e) => {
                  setSample(e.target.value || null);
                  setFile(null);
                }}
                style={selectStyle}
              >
                {file && <option value="">{file.name} (uploaded)</option>}
                {samples.map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.name}
                    {s.cached_blocks === s.total_blocks ? " (saved)" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label style={uploadButtonStyle}>
            <input
              key={file ? "has-file" : "no-file"}
              type="file"
              accept="image/png,image/jpeg"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              style={{ position: "absolute", width: 1, height: 1, opacity: 0 }}
            />
            {file ? "Change photo" : "Upload photo"}
          </label>
          <label style={checkboxLabelStyle} title="When off, every step is recomputed live (slow on CPU)">
            <input
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
              style={{ accentColor: colors.accent }}
            />
            Use saved results
          </label>
          <button
            onClick={handleRun}
            disabled={!runInput || running}
            style={runButtonStyle(running, !runInput)}
          >
            {running ? "Running…" : "Run pipeline"}
          </button>
        </div>
      </header>

      <main style={{ flex: 1, minHeight: 0 }}>
        <PipelineGraph
          blocks={blocks}
          enabledBlocks={enabledBlocks}
          onToggle={toggleBlock}
          graphState={graphState}
          onNodeClick={setSelectedBlockId}
        />
      </main>

      <OutputPanel
        block={blocks.find((b) => b.id === selectedBlockId) ?? null}
        blocks={blocks}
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

const fieldLabelStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  fontSize: 13,
  fontWeight: 600,
  color: colors.text,
  fontFamily: fonts.sans,
};

const selectStyle: CSSProperties = {
  fontFamily: fonts.sans,
  fontSize: 13,
  fontWeight: 400,
  color: colors.text,
  background: colors.surface,
  border: `1px solid ${colors.borderStrong}`,
  borderRadius: 8,
  padding: "7px 10px",
  maxWidth: 260,
};

const uploadButtonStyle: CSSProperties = {
  position: "relative",
  fontFamily: fonts.sans,
  fontSize: 13,
  fontWeight: 600,
  color: colors.text,
  background: colors.surface,
  border: `1px solid ${colors.borderStrong}`,
  borderRadius: 8,
  padding: "7px 14px",
  cursor: "pointer",
};

const checkboxLabelStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 6,
  fontSize: 13,
  color: colors.textMuted,
  fontFamily: fonts.sans,
  cursor: "pointer",
};

function runButtonStyle(running: boolean, disabled: boolean): CSSProperties {
  return {
    fontFamily: fonts.sans,
    fontSize: 13,
    fontWeight: 700,
    color: disabled ? colors.textMuted : colors.onAccent,
    background: disabled ? colors.surfaceRaised : colors.accent,
    opacity: running ? 0.75 : 1,
    border: "none",
    borderRadius: 8,
    padding: "9px 18px",
    cursor: disabled ? "not-allowed" : running ? "progress" : "pointer",
  };
}

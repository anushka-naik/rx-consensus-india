import type { CSSProperties } from "react";
import type { BlockMeta } from "./api";
import type { GraphState } from "./PipelineGraph";
import { colors, fonts } from "./theme";

interface Props {
  block: BlockMeta | null;
  graphState: GraphState;
  onClose: () => void;
}

export function OutputPanel({ block, graphState, onClose }: Props) {
  if (!block) return null;

  const error = graphState.error[block.id];
  const output = graphState.output[block.id] as Record<string, unknown> | undefined;

  return (
    <div
      style={{
        position: "fixed",
        right: 0,
        top: 0,
        bottom: 0,
        width: 420,
        maxWidth: "100%",
        background: colors.surface,
        borderLeft: `1px solid ${colors.border}`,
        display: "flex",
        flexDirection: "column",
        fontFamily: fonts.sans,
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "14px 16px",
          borderBottom: `1px solid ${colors.border}`,
          flexShrink: 0,
        }}
      >
        <h2 style={{ margin: 0, fontSize: 14, fontWeight: 600, color: colors.text }}>
          {block.label}
        </h2>
        <button onClick={onClose} style={closeButtonStyle}>
          Close
        </button>
      </div>

      <div style={{ padding: 16, overflowY: "auto", flex: 1 }}>
        {error && <pre style={consoleBlockStyle(colors.status.error)}>{error}</pre>}

        {!error &&
          block.kind === "condition" &&
          typeof output?.conditioned_image_png_base64 === "string" && (
            <img
              src={`data:image/png;base64,${output.conditioned_image_png_base64}`}
              alt="conditioned"
              style={{ maxWidth: "100%", borderRadius: 4, border: `1px solid ${colors.border}` }}
            />
          )}

        {!error && block.kind === "ocr" && (
          <pre style={consoleBlockStyle()}>{String(output?.text ?? "(no output yet)")}</pre>
        )}

        {!error && block.kind === "extract" && (
          <pre style={consoleBlockStyle()}>
            {output ? JSON.stringify(output.fields ?? output, null, 2) : "(no output yet)"}
          </pre>
        )}

        {!error && !output && (
          <p style={{ fontSize: 13, color: colors.textMuted, margin: 0 }}>
            Run the pipeline and click this node again once it finishes.
          </p>
        )}
      </div>
    </div>
  );
}

const closeButtonStyle: CSSProperties = {
  fontFamily: fonts.sans,
  fontSize: 12,
  fontWeight: 600,
  color: colors.canvas,
  background: colors.text,
  border: "none",
  borderRadius: 4,
  padding: "5px 12px",
  cursor: "pointer",
};

function consoleBlockStyle(accent?: string): CSSProperties {
  return {
    margin: 0,
    fontFamily: fonts.mono,
    fontSize: 12.5,
    lineHeight: 1.6,
    color: colors.text,
    textAlign: "left",
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
    background: colors.canvas,
    border: `1px solid ${accent ? `${accent}66` : colors.border}`,
    borderRadius: 4,
    padding: "12px 14px",
  };
}

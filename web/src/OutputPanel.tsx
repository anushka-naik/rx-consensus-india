import type { BlockMeta } from "./api";
import type { GraphState } from "./PipelineGraph";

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
        background: "#fff",
        borderLeft: "1px solid #ccc",
        padding: 16,
        overflowY: "auto",
      }}
    >
      <button onClick={onClose} style={{ float: "right" }}>
        Close
      </button>
      <h2>{block.label}</h2>

      {error && <pre style={{ color: "#b91c1c" }}>{error}</pre>}

      {!error && block.kind === "condition" && typeof output?.conditioned_image_png_base64 === "string" && (
        <img
          src={`data:image/png;base64,${output.conditioned_image_png_base64}`}
          alt="conditioned"
          style={{ maxWidth: "100%" }}
        />
      )}

      {!error && block.kind === "ocr" && (
        <pre style={{ whiteSpace: "pre-wrap" }}>{String(output?.text ?? "(no output yet)")}</pre>
      )}

      {!error && block.kind === "extract" && (
        <pre style={{ whiteSpace: "pre-wrap" }}>
          {output ? JSON.stringify(output.fields ?? output, null, 2) : "(no output yet)"}
        </pre>
      )}

      {!error && !output && <p>Run the pipeline and click this node again once it finishes.</p>}
    </div>
  );
}

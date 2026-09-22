import { Handle, Position } from "@xyflow/react";
import type { NodeData } from "./ConditionNode";

const STATUS_COLOR: Record<string, string> = {
  idle: "#e5e7eb",
  running: "#fde68a",
  done: "#bbf7d0",
  error: "#fecaca",
  skipped: "#e5e7eb",
};

export function ExtractNode({ data }: { data: NodeData }) {
  return (
    <div
      onClick={data.onClick}
      style={{
        padding: 10,
        borderRadius: 8,
        border: "2px solid #333",
        background: STATUS_COLOR[data.status] ?? "#fff",
        cursor: "pointer",
        minWidth: 200,
      }}
    >
      <Handle type="target" position={Position.Left} />
      <div style={{ fontWeight: 600 }}>{data.label}</div>
      <div style={{ fontSize: 12 }}>{data.status}</div>
    </div>
  );
}

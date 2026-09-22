import { Handle, Position } from "@xyflow/react";
import type { NodeData } from "./ConditionNode";

export interface OcrNodeData extends NodeData {
  id: string;
  slot: string;
  enabled: boolean;
  variantOptions: { id: string; label: string }[];
  onSelectVariant: (slot: string, blockId: string) => void;
}

const STATUS_COLOR: Record<string, string> = {
  idle: "#e5e7eb",
  running: "#fde68a",
  done: "#bbf7d0",
  error: "#fecaca",
  skipped: "#e5e7eb",
};

export function OcrNode({ data }: { data: OcrNodeData }) {
  return (
    <div
      style={{
        padding: 10,
        borderRadius: 8,
        border: data.enabled ? "2px solid #333" : "2px dashed #999",
        background: STATUS_COLOR[data.status] ?? "#fff",
        opacity: data.enabled ? 1 : 0.5,
        minWidth: 200,
      }}
    >
      <Handle type="target" position={Position.Left} />
      <div onClick={data.onClick} style={{ cursor: "pointer" }}>
        <div style={{ fontWeight: 600 }}>{data.label}</div>
        <div style={{ fontSize: 12 }}>{data.status}</div>
      </div>
      <select
        value={data.id}
        onChange={(e) => data.onSelectVariant(data.slot, e.target.value)}
        style={{ marginTop: 6, width: "100%" }}
      >
        {data.variantOptions.map((opt) => (
          <option key={opt.id} value={opt.id}>
            {opt.label}
          </option>
        ))}
      </select>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

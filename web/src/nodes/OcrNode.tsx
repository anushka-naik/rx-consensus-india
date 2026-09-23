import { Handle, Position } from "@xyflow/react";
import type { NodeData } from "./ConditionNode";
import { colors, fonts, type StatusKey } from "../theme";

export interface OcrNodeData extends NodeData {
  id: string;
  slot: string;
  enabled: boolean;
  variantOptions: { id: string; label: string }[];
  onSelectVariant: (slot: string, blockId: string) => void;
}

function statusVisuals(status: string, enabled: boolean) {
  const hue = colors.status[status as StatusKey] ?? colors.status.idle;
  const active = enabled && status !== "idle";
  return {
    border: active ? hue : colors.border,
    background: active ? `${hue}1A` : colors.surface,
    dot: hue,
  };
}

export function OcrNode({ data }: { data: OcrNodeData }) {
  const v = statusVisuals(data.status, data.enabled);
  return (
    <div
      style={{
        padding: "12px 14px",
        borderRadius: 6,
        border: `1px ${data.enabled ? "solid" : "dashed"} ${data.enabled ? v.border : colors.border}`,
        background: v.background,
        minWidth: 210,
        fontFamily: fonts.sans,
        textAlign: "left",
      }}
    >
      <Handle type="target" position={Position.Left} style={{ background: colors.borderStrong, border: "none" }} />
      <div onClick={data.onClick} style={{ cursor: "pointer" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: "50%",
              background: data.enabled ? v.dot : colors.textMuted,
              flexShrink: 0,
            }}
          />
          <span
            style={{
              fontSize: 13,
              fontWeight: 600,
              color: data.enabled ? colors.text : colors.textMuted,
            }}
          >
            {data.label}
          </span>
        </div>
        <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4, marginLeft: 15 }}>
          {data.enabled ? data.status : "not selected"}
        </div>
      </div>
      <select
        value={data.id}
        onChange={(e) => data.onSelectVariant(data.slot, e.target.value)}
        style={{
          marginTop: 10,
          width: "100%",
          fontFamily: fonts.sans,
          fontSize: 12,
          color: colors.text,
          background: colors.surfaceRaised,
          border: `1px solid ${colors.border}`,
          borderRadius: 4,
          padding: "5px 6px",
        }}
      >
        {data.variantOptions.map((opt) => (
          <option key={opt.id} value={opt.id}>
            {opt.label}
          </option>
        ))}
      </select>
      <Handle type="source" position={Position.Right} style={{ background: colors.borderStrong, border: "none" }} />
    </div>
  );
}

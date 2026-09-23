import { Handle, Position } from "@xyflow/react";
import type { NodeData } from "./ConditionNode";
import { colors, fonts, type StatusKey } from "../theme";

function statusVisuals(status: string) {
  const hue = colors.status[status as StatusKey] ?? colors.status.idle;
  const active = status !== "idle" && status !== "skipped";
  return {
    border: active ? hue : colors.border,
    background: active ? `${hue}1A` : colors.surface,
    dot: status === "skipped" ? colors.textMuted : hue,
  };
}

export function ExtractNode({ data }: { data: NodeData }) {
  const v = statusVisuals(data.status);
  return (
    <div
      onClick={data.onClick}
      style={{
        padding: "12px 14px",
        borderRadius: 6,
        border: `1px solid ${v.border}`,
        background: v.background,
        cursor: "pointer",
        minWidth: 210,
        fontFamily: fonts.sans,
        textAlign: "left",
      }}
    >
      <Handle type="target" position={Position.Left} style={{ background: colors.borderStrong, border: "none" }} />
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <span
          style={{
            width: 7,
            height: 7,
            borderRadius: "50%",
            background: v.dot,
            flexShrink: 0,
          }}
        />
        <span style={{ fontSize: 13, fontWeight: 600, color: colors.text }}>{data.label}</span>
      </div>
      <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4, marginLeft: 15 }}>
        {data.status}
      </div>
    </div>
  );
}

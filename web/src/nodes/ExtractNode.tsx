import { Handle, Position } from "@xyflow/react";
import { NodeShell, type NodeShellData } from "./NodeShell";
import { colors } from "../theme";

export function ExtractNode({ data }: { data: NodeShellData }) {
  return (
    <NodeShell data={data}>
      <Handle type="target" position={Position.Left} style={{ background: colors.borderStrong, border: "none" }} />
    </NodeShell>
  );
}

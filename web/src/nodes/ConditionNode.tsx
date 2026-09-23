import { Handle, Position } from "@xyflow/react";
import { NodeShell, type NodeShellData } from "./NodeShell";
import { colors } from "../theme";

export function ConditionNode({ data }: { data: NodeShellData }) {
  return (
    <NodeShell data={data}>
      <Handle type="source" position={Position.Right} style={{ background: colors.borderStrong, border: "none" }} />
    </NodeShell>
  );
}

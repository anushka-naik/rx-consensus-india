import { Handle, Position } from "@xyflow/react";
import { NodeShell, type NodeShellData } from "./NodeShell";

export function ConditionNode({ data }: { data: NodeShellData }) {
  return (
    <NodeShell data={data}>
      <Handle type="source" position={Position.Right} />
    </NodeShell>
  );
}

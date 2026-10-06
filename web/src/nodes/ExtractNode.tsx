import { Handle, Position } from "@xyflow/react";
import { NodeShell, type NodeShellData } from "./NodeShell";

export function ExtractNode({ data }: { data: NodeShellData }) {
  return (
    <NodeShell data={data}>
      <Handle type="target" position={Position.Left} />
      <Handle type="source" position={Position.Right} />
    </NodeShell>
  );
}

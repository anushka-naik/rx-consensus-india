import { useEffect } from "react";
import { ReactFlow, Background, useNodesState, useEdgesState, type Node, type Edge } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { BlockMeta, BlockStatus } from "./api";
import { ConditionNode } from "./nodes/ConditionNode";
import { OcrNode } from "./nodes/OcrNode";
import { ExtractNode } from "./nodes/ExtractNode";
import type { NodeShellData } from "./nodes/NodeShell";
import { colors } from "./theme";

const nodeTypes = {
  condition: ConditionNode,
  ocr: OcrNode,
  extract: ExtractNode,
};

const COLUMN_X: Record<BlockMeta["kind"], number> = {
  condition: 0,
  ocr: 340,
  extract: 680,
};
const ROW_Y = 150;

export interface GraphState {
  status: Record<string, BlockStatus>;
  output: Record<string, unknown>;
  error: Record<string, string>;
}

/** By default, enable everything except every slot's non-first alternate
 * (e.g. the second OCR engine) -- matches the old single-select default,
 * while every block stays independently toggleable from there. */
export function defaultEnabledBlocks(blocks: BlockMeta[]): Set<string> {
  const enabled = new Set<string>();
  const seenSlots = new Set<string>();
  for (const b of blocks) {
    if (!b.slot) {
      enabled.add(b.id);
    } else if (!seenSlots.has(b.slot)) {
      enabled.add(b.id);
      seenSlots.add(b.slot);
    }
  }
  return enabled;
}

function buildNodeData(
  b: BlockMeta,
  enabledBlocks: Set<string>,
  graphState: GraphState,
  onToggle: (blockId: string) => void,
  onNodeClick: (blockId: string) => void
): NodeShellData {
  return {
    label: b.label,
    status: graphState.status[b.id] ?? "idle",
    enabled: enabledBlocks.has(b.id),
    onToggle: () => onToggle(b.id),
    onClick: () => onNodeClick(b.id),
  };
}

interface Props {
  blocks: BlockMeta[];
  enabledBlocks: Set<string>;
  onToggle: (blockId: string) => void;
  graphState: GraphState;
  onNodeClick: (blockId: string) => void;
}

export function PipelineGraph({ blocks, enabledBlocks, onToggle, graphState, onNodeClick }: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges] = useEdgesState<Edge>([]);

  // Rebuilds node data (status/enabled/handlers) on every relevant change,
  // but reuses each node's *existing* position rather than recomputing the
  // column layout -- otherwise a drag would snap back on the next status
  // update. New nodes (first load) fall back to the column layout.
  useEffect(() => {
    setNodes((prev) => {
      const prevPositions = new Map(prev.map((n) => [n.id, n.position]));
      const kindCounts: Record<string, number> = {};
      return blocks.map((b) => {
        const row = kindCounts[b.kind] ?? 0;
        kindCounts[b.kind] = row + 1;
        return {
          id: b.id,
          type: b.kind,
          position: prevPositions.get(b.id) ?? { x: COLUMN_X[b.kind], y: row * ROW_Y },
          data: buildNodeData(b, enabledBlocks, graphState, onToggle, onNodeClick),
        };
      });
    });
  }, [blocks, enabledBlocks, graphState, onToggle, onNodeClick, setNodes]);

  useEffect(() => {
    setEdges(
      blocks.flatMap((b) =>
        b.depends_on.map((dep) => {
          const running = graphState.status[b.id] === "running";
          return {
            id: `${dep}->${b.id}`,
            source: dep,
            target: b.id,
            animated: running,
            style: { stroke: running ? colors.status.running : colors.borderStrong },
          };
        })
      )
    );
  }, [blocks, graphState, setEdges]);

  return (
    <div style={{ height: "100%", background: colors.canvas }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        nodeTypes={nodeTypes}
        colorMode="dark"
        fitView
      >
        <Background color={colors.border} gap={24} />
      </ReactFlow>
    </div>
  );
}

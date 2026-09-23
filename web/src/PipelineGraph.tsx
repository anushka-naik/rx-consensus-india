import { useCallback, useMemo } from "react";
import { ReactFlow, Background, type Node, type Edge } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { BlockMeta, BlockStatus } from "./api";
import { ConditionNode } from "./nodes/ConditionNode";
import { OcrNode } from "./nodes/OcrNode";
import { ExtractNode } from "./nodes/ExtractNode";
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

export interface GraphState {
  status: Record<string, BlockStatus>;
  output: Record<string, unknown>;
  error: Record<string, string>;
}

export function computeEnabledBlocks(
  blocks: BlockMeta[],
  selectedVariant: Record<string, string>
): string[] {
  return blocks.filter((b) => !b.slot || selectedVariant[b.slot] === b.id).map((b) => b.id);
}

interface Props {
  blocks: BlockMeta[];
  selectedVariant: Record<string, string>;
  onSelectVariant: (slot: string, blockId: string) => void;
  graphState: GraphState;
  onNodeClick: (blockId: string) => void;
}

export function PipelineGraph({
  blocks,
  selectedVariant,
  onSelectVariant,
  graphState,
  onNodeClick,
}: Props) {
  const isEnabled = useCallback(
    (block: BlockMeta): boolean => !block.slot || selectedVariant[block.slot] === block.id,
    [selectedVariant]
  );

  const { nodes, edges } = useMemo(() => {
    const kindCounts: Record<string, number> = {};
    const nodes: Node[] = blocks.map((b) => {
      const row = kindCounts[b.kind] ?? 0;
      kindCounts[b.kind] = row + 1;
      const variantOptions = b.slot
        ? blocks
            .filter((sibling) => sibling.slot === b.slot)
            .map((sibling) => ({ id: sibling.id, label: sibling.label }))
        : [];
      return {
        id: b.id,
        type: b.kind,
        position: { x: COLUMN_X[b.kind], y: row * 150 },
        data: {
          id: b.id,
          label: b.label,
          slot: b.slot,
          enabled: isEnabled(b),
          variantOptions,
          status: graphState.status[b.id] ?? "idle",
          onSelectVariant,
          onClick: () => onNodeClick(b.id),
        },
      };
    });

    const edges: Edge[] = blocks.flatMap((b) =>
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
    );

    return { nodes, edges };
  }, [blocks, isEnabled, graphState, onSelectVariant, onNodeClick]);

  return (
    <div style={{ height: "100%", background: colors.canvas }}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} colorMode="dark" fitView>
        <Background color={colors.border} gap={24} />
      </ReactFlow>
    </div>
  );
}

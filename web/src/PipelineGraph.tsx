import { useEffect, useState } from "react";
import {
  ReactFlow,
  Background,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { BlockMeta, BlockStatus } from "./api";
import { blockCopy, STAGES } from "./blockCopy";
import { ConditionNode } from "./nodes/ConditionNode";
import { OcrNode } from "./nodes/OcrNode";
import { ExtractNode } from "./nodes/ExtractNode";
import { AgreeNode } from "./nodes/AgreeNode";
import type { NodeShellData } from "./nodes/NodeShell";
import { colors, fonts } from "./theme";

/** Column heading above each stage; part of the canvas so it pans/zooms with the graph. */
function StageLabel({ data }: { data: { label: string } }) {
  return (
    <div
      style={{
        width: 248,
        fontFamily: fonts.sans,
        fontSize: 12.5,
        fontWeight: 600,
        color: colors.textMuted,
        paddingBottom: 8,
        borderBottom: `1px solid ${colors.borderStrong}`,
      }}
    >
      {data.label}
    </div>
  );
}

const nodeTypes = {
  condition: ConditionNode,
  ocr: OcrNode,
  extract: ExtractNode,
  // Same shape as an extractor: one input, one output.
  translate: ExtractNode,
  agree: AgreeNode,
  stage: StageLabel,
};

const COLUMN_GAP = 300;
const COLUMN_X = Object.fromEntries(STAGES.map((s, i) => [s.kind, i * COLUMN_GAP])) as Record<
  BlockMeta["kind"],
  number
>;
const ROW_Y = 150;
const STAGE_LABEL_Y = -64;
const FIT_VIEW_OPTIONS = { padding: 0.12 };

export interface GraphState {
  status: Record<string, BlockStatus>;
  output: Record<string, unknown>;
  error: Record<string, string>;
  cached: Record<string, boolean>;
  detail?: Record<string, string>;
  failureDetails?: Record<string, import("./api").FailureDetails>;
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

/** Mirrors the backend's reachability rule (api/graph.py): a block runs
 * only if it's on and its inputs can run -- all of them, or any one for
 * the agreement block, which compares whichever extractions finished. */
function reachableBlocks(blocks: BlockMeta[], enabled: Set<string>): Set<string> {
  const reachable = new Set<string>();
  let changed = true;
  while (changed) {
    changed = false;
    for (const b of blocks) {
      if (reachable.has(b.id) || !enabled.has(b.id)) continue;
      const deps = b.depends_on.map((d) => reachable.has(d));
      const ok = b.kind === "agree" ? deps.some(Boolean) : deps.every(Boolean);
      if (ok) {
        reachable.add(b.id);
        changed = true;
      }
    }
  }
  return reachable;
}

function buildNodeData(
  b: BlockMeta,
  enabledBlocks: Set<string>,
  reachable: Set<string>,
  graphState: GraphState,
  onToggle: (blockId: string) => void,
  onNodeClick: (blockId: string) => void
): NodeShellData {
  const copy = blockCopy(b);
  const status = graphState.status[b.id] ?? (reachable.has(b.id) ? "idle" : "inactive");
  return {
    label: copy.title,
    caption: copy.caption,
    status,
    enabled: enabledBlocks.has(b.id),
    onToggle: () => onToggle(b.id),
    onClick: () => onNodeClick(b.id),
    cached: graphState.cached[b.id] ?? false,
    output: graphState.output[b.id],
    detail: graphState.detail?.[b.id],
  };
}

function stageNodes(blocks: BlockMeta[]): Node[] {
  const present = new Set(blocks.map((b) => b.kind));
  return STAGES.filter((s) => present.has(s.kind)).map((s) => ({
    id: `stage:${s.kind}`,
    type: "stage",
    position: { x: COLUMN_X[s.kind], y: STAGE_LABEL_Y },
    data: { label: s.label },
    draggable: false,
    selectable: false,
    focusable: false,
  }));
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
  const [flow, setFlow] = useState<ReactFlowInstance | null>(null);

  // fitView only runs on first render; keep the whole pipeline in view
  // when the presenter resizes the window or changes displays.
  useEffect(() => {
    if (!flow) return;
    const refit = () => flow.fitView(FIT_VIEW_OPTIONS);
    window.addEventListener("resize", refit);
    return () => window.removeEventListener("resize", refit);
  }, [flow]);

  // Rebuilds node data (status/enabled/handlers) on every relevant change,
  // but reuses each node's *existing* position rather than recomputing the
  // column layout -- otherwise a drag would snap back on the next status
  // update. New nodes (first load) fall back to the column layout.
  useEffect(() => {
    setNodes((prev) => {
      const prevPositions = new Map(prev.map((n) => [n.id, n.position]));
      const kindCounts: Record<string, number> = {};
      const reachable = reachableBlocks(blocks, enabledBlocks);
      const blockNodes = blocks.map((b) => {
        const row = kindCounts[b.kind] ?? 0;
        kindCounts[b.kind] = row + 1;
        return {
          id: b.id,
          type: b.kind,
          // The agreement block sits level with the middle extractor it fans in from.
          position: prevPositions.get(b.id) ?? {
            x: COLUMN_X[b.kind],
            y: b.kind === "agree" ? ROW_Y : row * ROW_Y,
          },
          data: buildNodeData(b, enabledBlocks, reachable, graphState, onToggle, onNodeClick),
        };
      });
      return [...stageNodes(blocks), ...blockNodes];
    });
  }, [blocks, enabledBlocks, graphState, onToggle, onNodeClick, setNodes]);

  useEffect(() => {
    setEdges(
      blocks.flatMap((b) =>
        b.depends_on.map((dep) => {
          const running = graphState.status[b.id] === "running";
          const live = enabledBlocks.has(b.id) && enabledBlocks.has(dep);
          return {
            id: `${dep}->${b.id}`,
            source: dep,
            target: b.id,
            animated: running,
            style: {
              stroke: running ? colors.accent : live ? colors.borderStrong : colors.border,
              strokeWidth: running ? 1.75 : 1.25,
              strokeDasharray: live ? undefined : "4 4",
            },
          };
        })
      )
    );
  }, [blocks, enabledBlocks, graphState, setEdges]);

  return (
    <div style={{ height: "100%", background: colors.canvas }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        nodeTypes={nodeTypes}
        onInit={setFlow}
        colorMode="light"
        fitView
        fitViewOptions={FIT_VIEW_OPTIONS}
      >
        <Background color="#e2ded5" gap={20} size={1.2} />
      </ReactFlow>
    </div>
  );
}

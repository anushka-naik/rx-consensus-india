import { useEffect, useMemo, useState } from "react";
import { fetchBlocks, type BlockMeta } from "./api";
import { PipelineGraph, computeEnabledBlocks, type GraphState } from "./PipelineGraph";

const EMPTY_GRAPH_STATE: GraphState = { status: {}, output: {}, error: {} };

export default function App() {
  const [blocks, setBlocks] = useState<BlockMeta[]>([]);
  const [selectedVariant, setSelectedVariant] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchBlocks()
      .then((fetched) => {
        setBlocks(fetched);
        const defaults: Record<string, string> = {};
        for (const b of fetched) {
          if (b.slot && !(b.slot in defaults)) defaults[b.slot] = b.id;
        }
        setSelectedVariant(defaults);
      })
      .catch((e) => setError(String(e)));
  }, []);

  const enabledBlocks = useMemo(
    () => computeEnabledBlocks(blocks, selectedVariant),
    [blocks, selectedVariant]
  );

  if (error) return <div>Failed to load pipeline: {error}</div>;
  if (blocks.length === 0) return <div>Loading pipeline…</div>;

  return (
    <div>
      <h1>Phase 1 pipeline demo</h1>
      <p>Enabled blocks: {enabledBlocks.join(", ")}</p>
      <PipelineGraph
        blocks={blocks}
        selectedVariant={selectedVariant}
        onSelectVariant={(slot, blockId) =>
          setSelectedVariant((prev) => ({ ...prev, [slot]: blockId }))
        }
        graphState={EMPTY_GRAPH_STATE}
        onNodeClick={() => {}}
      />
    </div>
  );
}

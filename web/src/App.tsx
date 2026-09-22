import { useEffect, useState } from "react";
import { fetchBlocks, type BlockMeta } from "./api";

export default function App() {
  const [blocks, setBlocks] = useState<BlockMeta[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchBlocks().then(setBlocks).catch((e) => setError(String(e)));
  }, []);

  if (error) return <div>Failed to load pipeline: {error}</div>;

  return (
    <div>
      <h1>Pipeline blocks</h1>
      <ul>
        {blocks.map((b) => (
          <li key={b.id}>
            {b.id} ({b.kind}) depends on: {b.depends_on.join(", ") || "none"}
          </li>
        ))}
      </ul>
    </div>
  );
}

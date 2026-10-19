import type { CSSProperties } from "react";
import type { BlockMeta } from "./api";
import { colors, fonts } from "./theme";

interface Props {
  blocks: BlockMeta[];
  enabledBlocks: Set<string>;
  onSetEnabled: (blockIds: string[], enabled: boolean) => void;
  busy: boolean;
}

interface Reader {
  id: string;
  label: string;
  blockIds: string[];
}

/** A photo reader is an extraction block that reads the page image itself
 * (it depends on the conditioning step), paired with the translation block
 * that cleans up its output. Nothing here names a specific model. */
function photoReaders(blocks: BlockMeta[]): Reader[] {
  return blocks
    .filter((b) => b.kind === "extract" && b.depends_on.includes("condition"))
    .map((extract) => {
      const translate = blocks.find((b) => b.kind === "translate" && b.depends_on.includes(extract.id));
      return {
        id: extract.id,
        label: extract.short_label ?? extract.label,
        blockIds: [extract.id, ...(translate ? [translate.id] : [])],
      };
    });
}

export function PhotoReaderPicker({ blocks, enabledBlocks, onSetEnabled, busy }: Props) {
  const readers = photoReaders(blocks);
  if (readers.length === 0) return null;
  const selected = readers.filter((r) => enabledBlocks.has(r.id)).length;
  const allSelected = selected === readers.length;

  return (
    <div style={barStyle} role="group" aria-label="Photo readers">
      <span style={{ fontSize: 13, fontWeight: 600 }}>Read the photo with</span>
      {readers.map((r) => {
        const on = enabledBlocks.has(r.id);
        return (
          <button
            key={r.id}
            aria-pressed={on}
            disabled={busy}
            onClick={() => onSetEnabled(r.blockIds, !on)}
            style={chipStyle(on)}
          >
            {r.label}
          </button>
        );
      })}
      <button
        aria-pressed={allSelected}
        disabled={busy}
        onClick={() => onSetEnabled(readers.flatMap((r) => r.blockIds), true)}
        style={chipStyle(allSelected)}
      >
        All
      </button>
      <span style={{ fontSize: 12.5, color: colors.textMuted }}>
        {selected === 0
          ? "No photo reader selected"
          : `${selected} of ${readers.length} selected. Click a step in the graph to see its output.`}
      </span>
    </div>
  );
}

const barStyle: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "center",
  gap: 8,
  padding: "10px 24px",
  background: colors.surface,
  borderBottom: `1px solid ${colors.border}`,
  fontFamily: fonts.sans,
  color: colors.text,
  flexShrink: 0,
};

function chipStyle(on: boolean): CSSProperties {
  return {
    fontFamily: fonts.sans,
    fontSize: 13,
    fontWeight: 600,
    color: on ? colors.onAccent : colors.text,
    background: on ? colors.accent : colors.surface,
    border: `1px solid ${on ? colors.accent : colors.borderStrong}`,
    borderRadius: 999,
    padding: "5px 14px",
    cursor: "pointer",
  };
}

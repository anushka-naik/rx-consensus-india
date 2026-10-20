import { useMemo, useState } from "react";
import type { AgreementLevel, AgreementRow, OcrRegion } from "./api";
import { agreementColors, colors } from "./theme";

const UNMATCHED = "#aeaeb2";
const WORST_FIRST: AgreementLevel[] = ["conflict", "majority", "agree"];

function fold(text: string): string {
  return text
    .toLowerCase()
    .replace(/़/g, "")
    .replace(/[०-९]/g, (d) => String("०१२३४५६७८९".indexOf(d)))
    .replace(/[\s.,:;()\-/]+/g, "");
}

/** An original (pre-translation) string paired with its translation, taken
 * from a translate step. Lines on the page are Devanagari, so they match
 * the original; the agreement table holds the translated values. */
export interface ValuePair { original: string; translated: string }

export function pairsFrom(original: unknown, translated: unknown): ValuePair[] {
  if (typeof original === "string" && typeof translated === "string") return [{ original, translated }];
  if (original && translated && typeof original === "object" && typeof translated === "object") {
    if (Array.isArray(original) && Array.isArray(translated)) {
      return original.flatMap((item, i) => pairsFrom(item, translated[i]));
    }
    if (!Array.isArray(original) && !Array.isArray(translated)) {
      return Object.keys(original as object).flatMap((k) =>
        pairsFrom((original as Record<string, unknown>)[k], (translated as Record<string, unknown>)[k]),
      );
    }
  }
  return [];
}

function similarity(a: string, b: string): number {
  if (!a.length || !b.length) return 0;
  const prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    let diagonal = prev[0];
    prev[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const above = prev[j];
      prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diagonal + (a[i - 1] === b[j - 1] ? 0 : 1));
      diagonal = above;
    }
  }
  return 1 - prev[b.length] / Math.max(a.length, b.length);
}

/** Whether a line of text contains this value, allowing small spelling
 * differences between readers (a window of words at least 75% similar). */
function linkedToLine(lineText: string, value: string): boolean {
  const v = fold(value);
  const line = fold(lineText);
  if (v.length < 4 || line.length < 3) return false;
  if (line.includes(v) || v.includes(line)) return true;
  const words = lineText.split(/[\s.,:;()\-/]+/).filter(Boolean);
  const size = Math.max(1, value.split(/\s+/).filter(Boolean).length);
  for (let i = 0; i + size <= words.length; i++) {
    if (similarity(fold(words.slice(i, i + size).join("")), v) >= 0.75) return true;
  }
  return false;
}

/** Two folded strings refer to the same thing (for translated values). */
const linked = (a: string, b: string) =>
  a.length >= 3 && b.length >= 3 && (a.includes(b) || b.includes(a) || similarity(a, b) >= 0.8);

/** The most serious agreement level among the fields that this line of text
 * matches, either directly or through its translation. */
export function levelForLine(text: string, rows: AgreementRow[], pairs: ValuePair[] = []): AgreementLevel | null {
  const candidates = new Set<string>();
  for (const pair of pairs) {
    if (linkedToLine(text, pair.original)) candidates.add(fold(pair.translated));
  }
  const hits = new Set<AgreementLevel>();
  for (const row of rows) {
    for (const value of Object.values(row.values)) {
      if (!value) continue;
      if (linkedToLine(text, value) || [...candidates].some((c) => linked(c, fold(value)))) hits.add(row.level);
    }
  }
  return WORST_FIRST.find((level) => hits.has(level)) ?? null;
}

const LEVEL_LABEL: Record<AgreementLevel, string> = {
  agree: "Agreed",
  majority: "Majority",
  conflict: "Conflict",
};

export function PageOverlay({
  image, regions, dimensions, rows, pairs,
}: {
  image: string | null;
  regions: OcrRegion[];
  dimensions: [number, number] | undefined;
  rows: AgreementRow[] | null;
  pairs: ValuePair[];
}) {
  const [hovered, setHovered] = useState<number | null>(null);
  const classified = useMemo(
    () => regions.map((r) => ({ region: r, level: rows ? levelForLine(r.text, rows, pairs) : null })),
    [regions, rows, pairs],
  );
  const counts = useMemo(() => {
    const c: Record<string, number> = { agree: 0, majority: 0, conflict: 0, none: 0 };
    for (const { level } of classified) c[level ?? "none"] += 1;
    return c;
  }, [classified]);

  if (!image || !dimensions) {
    return <p style={{ fontSize: 13, color: colors.textMuted }}>Page image unavailable for this step.</p>;
  }
  const [height, width] = dimensions;
  const active = hovered !== null ? classified[hovered] : null;

  return (
    <figure style={{ margin: "0 0 18px" }}>
      <div style={{ position: "relative", lineHeight: 0, borderRadius: 10, overflow: "hidden", border: `0.5px solid ${colors.borderStrong}` }}>
        <img src={`data:image/png;base64,${image}`} alt="The conditioned page with detected lines" style={{ width: "100%", display: "block" }} />
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
          style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
          aria-label="Detected text lines"
        >
          {classified.map(({ region, level }, i) => {
            const color = level ? agreementColors[level] : UNMATCHED;
            const points = region.bbox.map(([x, y]) => `${x},${y}`).join(" ");
            return (
              <polygon
                key={i}
                points={points}
                fill={color}
                fillOpacity={hovered === i ? 0.35 : 0.14}
                stroke={color}
                strokeWidth={hovered === i ? 3 : 1.5}
                vectorEffect="non-scaling-stroke"
                onMouseEnter={() => setHovered(i)}
                onMouseLeave={() => setHovered(null)}
                style={{ cursor: "default" }}
              >
                <title>{`${region.text} · ${level ? LEVEL_LABEL[level] : "no matching field"}`}</title>
              </polygon>
            );
          })}
        </svg>
      </div>
      <figcaption style={{ marginTop: 10, fontSize: 12.5, color: colors.textMuted, lineHeight: 1.6 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
          <Legend color={agreementColors.agree} label={`Agreed · ${counts.agree}`} />
          <Legend color={agreementColors.majority} label={`Majority · ${counts.majority}`} />
          <Legend color={agreementColors.conflict} label={`Conflict · ${counts.conflict}`} />
          <Legend color={UNMATCHED} label={`No matching field · ${counts.none}`} />
        </div>
        <div style={{ marginTop: 6, minHeight: 20, color: colors.text }}>
          {active ? `${active.region.text}  —  ${active.level ? LEVEL_LABEL[active.level] : "no matching field"}` : "Hover a line to see its text and agreement."}
        </div>
      </figcaption>
    </figure>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <span aria-hidden style={{ width: 10, height: 10, borderRadius: 3, background: color, opacity: 0.8 }} />
      {label}
    </span>
  );
}

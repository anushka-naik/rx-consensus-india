/**
 * Clinical research palette: a light, paper-like surface where color is
 * reserved for meaning. Indigo marks interaction and live activity;
 * teal / amber / red carry the agreement verdicts (and block outcomes),
 * chosen dark enough to read as text on white.
 */
export const colors = {
  canvas: "#f5f7fa",
  surface: "#ffffff",
  surfaceRaised: "#eef1f5",
  border: "#e8ecf0",
  borderStrong: "#cbd3dc",
  text: "#0f172a",
  textMuted: "#64748b",
  accent: "#6366f1",
  accentSoft: "#eef0fe",
  onAccent: "#ffffff",
  status: {
    idle: "#94a3b8",
    running: "#6366f1",
    done: "#0f766e",
    error: "#b91c1c",
    skipped: "#94a3b8",
  },
} as const;

/** Agreement verdicts: agree reads as "confirmed", majority as "caution",
 * conflict as "needs review". */
export const agreementColors = {
  agree: "#0f766e",
  majority: "#b45309",
  conflict: "#b91c1c",
} as const;

export type StatusKey = keyof typeof colors.status;

export const fonts = {
  sans: "'Plus Jakarta Sans', system-ui, -apple-system, 'Segoe UI', sans-serif",
  mono: "'Fira Code', ui-monospace, 'SFMono-Regular', Menlo, monospace",
};

export const shadow = {
  card: "0 1px 2px rgba(15, 23, 42, 0.04)",
  sheet: "-12px 0 32px rgba(15, 23, 42, 0.08)",
};

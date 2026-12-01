/**
 * Clinical research palette: a light, paper-like surface where color is
 * reserved for meaning. Indigo marks interaction and live activity;
 * teal / amber / red carry the agreement verdicts (and block outcomes),
 * chosen dark enough to read as text on white.
 */
export const colors = {
  canvas: "#f6f5f1",
  surface: "#ffffff",
  surfaceRaised: "#f1efe9",
  border: "#e3e0d8",
  borderStrong: "#c9c5bb",
  text: "#1b1e24",
  textMuted: "#6c707a",
  accent: "#2547a6",
  accentSoft: "#eaeff9",
  onAccent: "#ffffff",
  status: {
    idle: "#aeaeb2",
    running: "#2547a6",
    done: "#1e7a4c",
    error: "#b3261e",
    skipped: "#aeaeb2",
  },
} as const;

/** Agreement verdicts: agree reads as "confirmed", majority as "caution",
 * conflict as "needs review". */
export const agreementColors = {
  agree: "#1e7a4c",
  majority: "#a95a07",
  conflict: "#b3261e",
} as const;

export type StatusKey = keyof typeof colors.status;

export const fonts = {
  sans: "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Helvetica Neue', system-ui, sans-serif",
  mono: "ui-monospace, 'SF Mono', Menlo, monospace",
};

export const shadow = {
  card: "0 1px 2px rgba(0, 0, 0, 0.04), 0 0 0 0.5px rgba(0, 0, 0, 0.05)",
  sheet: "-16px 0 40px rgba(0, 0, 0, 0.10)",
};

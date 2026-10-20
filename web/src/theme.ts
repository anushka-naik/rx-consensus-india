/**
 * Clinical research palette: a light, paper-like surface where color is
 * reserved for meaning. Indigo marks interaction and live activity;
 * teal / amber / red carry the agreement verdicts (and block outcomes),
 * chosen dark enough to read as text on white.
 */
export const colors = {
  canvas: "#f5f5f7",
  surface: "#ffffff",
  surfaceRaised: "#f0f0f2",
  border: "#e5e5ea",
  borderStrong: "#c7c7cc",
  text: "#1d1d1f",
  textMuted: "#6e6e73",
  accent: "#0071e3",
  accentSoft: "#eaf3ff",
  onAccent: "#ffffff",
  status: {
    idle: "#aeaeb2",
    running: "#0071e3",
    done: "#248a3d",
    error: "#d70015",
    skipped: "#aeaeb2",
  },
} as const;

/** Agreement verdicts: agree reads as "confirmed", majority as "caution",
 * conflict as "needs review". */
export const agreementColors = {
  agree: "#248a3d",
  majority: "#c93400",
  conflict: "#d70015",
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

/**
 * "Diagnostic console" palette: a clinical-pipeline demo reads like lab
 * equipment for medical documents -- precise, legible, low-chroma, with
 * color reserved for status signaling (like a vitals monitor) rather
 * than decoration. Three distinct status hues, not one accent-on-black.
 */
export const colors = {
  canvas: "#14181B",
  surface: "#1C2126",
  surfaceRaised: "#232931",
  border: "#2A3138",
  borderStrong: "#3A424B",
  text: "#E8ECEF",
  textMuted: "#8A94A0",
  accent: "#5AA9E6",
  status: {
    idle: "#3D4550",
    running: "#C89B3C",
    done: "#4A9B8E",
    error: "#C1544B",
    skipped: "#3D4550",
  },
} as const;

export type StatusKey = keyof typeof colors.status;

export const fonts = {
  sans: "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  mono: "ui-monospace, 'SFMono-Regular', Menlo, Consolas, monospace",
};

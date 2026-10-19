import { colors, fonts, shadow, type StatusKey } from "../theme";

export interface NodeShellData {
  label: string;
  caption?: string | null;
  status: string;
  enabled: boolean;
  onToggle: () => void;
  onClick: () => void;
  cached?: boolean;
  detail?: string;
  footer?: React.ReactNode;
  [key: string]: unknown;
}

const STATUS_TEXT: Record<string, string> = {
  idle: "Waiting",
  running: "Running",
  done: "Complete",
  error: "Failed",
  skipped: "Skipped",
  inactive: "Input step is off",
};

function statusLine(data: NodeShellData): string {
  if (!data.enabled) return "Off";
  if (data.status === "running" && data.detail) return data.detail;
  const text = STATUS_TEXT[data.status] ?? data.status;
  return data.status === "done" && data.cached ? `${text}, from cache` : text;
}

function borderColor(data: NodeShellData): string {
  if (!data.enabled) return colors.borderStrong;
  if (data.status === "running") return colors.accent;
  if (data.status === "error") return colors.status.error;
  return colors.border;
}

export function NodeShell({ data, children }: { data: NodeShellData; children?: React.ReactNode }) {
  const hue = colors.status[data.status as StatusKey] ?? colors.status.idle;
  const running = data.enabled && data.status === "running";
  return (
    <div
      style={{
        position: "relative",
        width: 248,
        padding: "12px 14px 12px 16px",
        borderRadius: 10,
        border: `1px ${data.enabled ? "solid" : "dashed"} ${borderColor(data)}`,
        boxShadow: running ? `0 0 0 3px ${colors.accentSoft}` : shadow.card,
        background: colors.surface,
        opacity: data.enabled ? 1 : 0.6,
        fontFamily: fonts.sans,
        textAlign: "left",
        transition: "box-shadow 160ms ease, border-color 160ms ease",
      }}
    >
      {children}
      <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
        <div
          role="button"
          tabIndex={0}
          onClick={data.onClick}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && data.onClick()}
          style={{ cursor: "pointer", flex: 1, minWidth: 0, outlineOffset: 4 }}
          aria-label={`Show output of ${data.label}`}
        >
          <div style={{ fontSize: 13.5, fontWeight: 700, color: colors.text, lineHeight: 1.3 }}>
            {data.label}
          </div>
          {data.caption && (
            <div style={{ fontSize: 12, color: colors.textMuted, marginTop: 2, lineHeight: 1.35 }}>
              {data.caption}
            </div>
          )}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 6,
              marginTop: 8,
              fontSize: 11.5,
              fontWeight: 600,
              color: data.enabled && data.status !== "idle" ? hue : colors.textMuted,
            }}
          >
            <span
              aria-hidden
              style={{
                width: 6,
                height: 6,
                borderRadius: "50%",
                background: data.enabled ? hue : colors.borderStrong,
                flexShrink: 0,
              }}
            />
            {statusLine(data)}
          </div>
        </div>
        <ToggleSwitch enabled={data.enabled} label={data.label} onToggle={data.onToggle} />
      </div>
      {data.footer}
    </div>
  );
}

function ToggleSwitch({
  enabled,
  label,
  onToggle,
}: {
  enabled: boolean;
  label: string;
  onToggle: () => void;
}) {
  return (
    <button
      onClick={(e) => {
        e.stopPropagation();
        onToggle();
      }}
      aria-pressed={enabled}
      aria-label={enabled ? `Turn off ${label}` : `Turn on ${label}`}
      title={enabled ? "Included in the run" : "Excluded from the run"}
      style={{
        width: 30,
        height: 17,
        borderRadius: 999,
        border: "none",
        padding: 2,
        marginTop: 1,
        background: enabled ? colors.accent : colors.borderStrong,
        cursor: "pointer",
        display: "flex",
        justifyContent: enabled ? "flex-end" : "flex-start",
        flexShrink: 0,
      }}
    >
      <span
        style={{
          width: 13,
          height: 13,
          borderRadius: "50%",
          background: colors.surface,
          display: "block",
          boxShadow: "0 1px 2px rgba(15, 23, 42, 0.2)",
        }}
      />
    </button>
  );
}

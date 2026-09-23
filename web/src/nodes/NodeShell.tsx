import { colors, fonts, type StatusKey } from "../theme";

export interface NodeShellData {
  label: string;
  status: string;
  enabled: boolean;
  onToggle: () => void;
  onClick: () => void;
  [key: string]: unknown;
}

function statusVisuals(status: string, enabled: boolean) {
  const hue = colors.status[status as StatusKey] ?? colors.status.idle;
  const active = enabled && status !== "idle" && status !== "skipped";
  return {
    border: active ? hue : colors.border,
    background: active ? `${hue}1A` : colors.surface,
    dot: !enabled || status === "skipped" ? colors.textMuted : hue,
  };
}

export function NodeShell({ data, children }: { data: NodeShellData; children?: React.ReactNode }) {
  const v = statusVisuals(data.status, data.enabled);
  return (
    <div
      style={{
        position: "relative",
        padding: "12px 14px",
        borderRadius: 6,
        border: `1px ${data.enabled ? "solid" : "dashed"} ${v.border}`,
        background: v.background,
        minWidth: 210,
        fontFamily: fonts.sans,
        textAlign: "left",
      }}
    >
      {children}
      <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
        <div onClick={data.onClick} style={{ cursor: "pointer", flex: 1, minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span
              style={{ width: 7, height: 7, borderRadius: "50%", background: v.dot, flexShrink: 0 }}
            />
            <span
              style={{
                fontSize: 13,
                fontWeight: 600,
                color: data.enabled ? colors.text : colors.textMuted,
              }}
            >
              {data.label}
            </span>
          </div>
          <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4, marginLeft: 15 }}>
            {data.enabled ? data.status : "disabled"}
          </div>
        </div>
        <ToggleSwitch enabled={data.enabled} onToggle={data.onToggle} />
      </div>
    </div>
  );
}

function ToggleSwitch({ enabled, onToggle }: { enabled: boolean; onToggle: () => void }) {
  return (
    <button
      onClick={(e) => {
        e.stopPropagation();
        onToggle();
      }}
      aria-pressed={enabled}
      aria-label={enabled ? "Disable this block" : "Enable this block"}
      style={{
        width: 30,
        height: 17,
        borderRadius: 999,
        border: "none",
        padding: 2,
        marginTop: 2,
        background: enabled ? colors.accent : colors.surfaceRaised,
        cursor: "pointer",
        display: "flex",
        justifyContent: enabled ? "flex-end" : "flex-start",
        flexShrink: 0,
      }}
    >
      <span style={{ width: 13, height: 13, borderRadius: "50%", background: colors.text, display: "block" }} />
    </button>
  );
}

import { Handle, Position } from "@xyflow/react";
import { NodeShell, type NodeShellData } from "./NodeShell";
import type { AgreementLevel, AgreementOutput, AgreementSummary } from "../api";
import { agreementColors, colors } from "../theme";

const LEVELS: AgreementLevel[] = ["agree", "majority", "conflict"];

function ProportionBar({ summary }: { summary: AgreementSummary }) {
  const total = LEVELS.reduce((n, l) => n + summary[l], 0) || 1;
  return (
    <div
      role="img"
      aria-label={LEVELS.map((l) => `${summary[l]} ${l}`).join(", ")}
      style={{ display: "flex", height: 6, borderRadius: 3, overflow: "hidden", background: colors.border }}
    >
      {LEVELS.map((level) => (
        <div
          key={level}
          style={{ width: `${(summary[level] / total) * 100}%`, background: agreementColors[level] }}
        />
      ))}
    </div>
  );
}

export function AgreeNode({ data }: { data: NodeShellData }) {
  const output = data.output as AgreementOutput | undefined;
  const footer = output && output.rows.length > 0 && (
    <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${colors.border}` }}>
      <ProportionBar summary={output.summary} />
      <div style={{ display: "flex", gap: 12, marginTop: 8, fontSize: 12 }}>
        {LEVELS.map((level) => (
          <span key={level} style={{ color: colors.text }}>
            <strong style={{ color: agreementColors[level], fontWeight: 700 }}>
              {output.summary[level]}
            </strong>{" "}
            {level}
          </span>
        ))}
      </div>
      <div style={{ fontSize: 11.5, color: colors.textMuted, marginTop: 6, lineHeight: 1.4 }}>
        {Math.round((output.summary.agreement_rate ?? 0) * 100)}% of fields unanimous across{" "}
        {output.sources.length} extractions
        {output.before_translation && (
          <>
            <br />
            Before translation: {output.before_translation.agree} agree,{" "}
            {output.before_translation.majority} majority
          </>
        )}
      </div>
    </div>
  );

  return (
    <NodeShell data={{ ...data, footer }}>
      <Handle type="target" position={Position.Left} />
    </NodeShell>
  );
}

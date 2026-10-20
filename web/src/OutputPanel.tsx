import { Fragment, useState, type CSSProperties } from "react";
import type { AgreementOutput, AgreementRow, BlockMeta, OcrRegion, TranslateOutput, InferenceAttempt } from "./api";
import { FailureNotice, InferenceNotice } from "./InferenceNotice";
import { PageOverlay, pairsFrom } from "./PageOverlay";
import { blockCopy, sourceLabel } from "./blockCopy";
import type { GraphState } from "./PipelineGraph";
import { agreementColors, colors, fonts, shadow } from "./theme";

interface Props {
  block: BlockMeta | null;
  blocks: BlockMeta[];
  graphState: GraphState;
  onClose: () => void;
}

export function OutputPanel({ block, blocks, graphState, onClose }: Props) {
  if (!block) return null;

  const error = graphState.error[block.id];
  const status = graphState.status[block.id] ?? "idle";
  const output = graphState.output[block.id] as Record<string, unknown> | undefined;
  const copy = blockCopy(block);

  return (
    <aside
      aria-label={`${copy.title} output`}
      style={{
        position: "fixed",
        right: 0,
        top: 0,
        bottom: 0,
        width: block.kind === "agree" ? 860 : block.kind === "ocr" ? 620 : 460,
        maxWidth: "100%",
        background: colors.surface,
        borderLeft: `1px solid ${colors.border}`,
        boxShadow: shadow.sheet,
        display: "flex",
        flexDirection: "column",
        fontFamily: fonts.sans,
        color: colors.text,
        zIndex: 10,
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "space-between",
          gap: 16,
          padding: "20px 24px 16px",
          borderBottom: `1px solid ${colors.border}`,
          flexShrink: 0,
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>{copy.title}</h2>
          {copy.caption && (
            <p style={{ margin: "3px 0 0", fontSize: 13, color: colors.textMuted }}>{copy.caption}</p>
          )}
        </div>
        <button onClick={onClose} style={closeButtonStyle}>
          Close
        </button>
      </div>

      <div style={{ padding: "20px 24px 32px", overflowY: "auto", flex: 1 }}>
        {error && <FailureNotice message={error} details={graphState.failureDetails?.[block.id]} />}
        {!error && <InferenceNotice attempts={output?.inference as InferenceAttempt[] | undefined} />}

        {!error &&
          block.kind === "condition" &&
          typeof output?.conditioned_image_png_base64 === "string" && (
            <figure style={{ margin: 0 }}>
              <img
                src={`data:image/png;base64,${output.conditioned_image_png_base64}`}
                alt="The page after conditioning"
                style={{ maxWidth: "100%", borderRadius: 6, border: `1px solid ${colors.border}` }}
              />
              <figcaption style={captionStyle}>
                The page after deskewing and shadow flattening; this is what every
                later step reads.
              </figcaption>
            </figure>
          )}

        {!error && block.kind === "ocr" && output && (
          <>
            <SectionHeading>Recognized text</SectionHeading>
            <pre style={codeFrameStyle}>{String(output.text || "No text was detected.")}</pre>
            {Array.isArray(output.regions) && (
              <>
                <div style={{ marginTop: 22 }}><SectionHeading>Lines on the page</SectionHeading></div>
                <PageOverlay
                  image={(graphState.output["condition"] as { conditioned_image_png_base64?: string } | undefined)?.conditioned_image_png_base64 ?? null}
                  regions={output.regions as OcrRegion[]}
                  dimensions={output.dimensions as [number, number] | undefined}
                  rows={(graphState.output["agreement"] as AgreementOutput | undefined)?.rows ?? null}
                  pairs={blocks
                    .filter((b) => b.kind === "translate")
                    .flatMap((b) => {
                      const t = graphState.output[b.id] as TranslateOutput | undefined;
                      return t ? pairsFrom(t.original_fields, t.fields) : [];
                    })}
                />
              </>
            )}
          </>
        )}

        {!error && block.kind === "extract" && output && (
          <>
            <SectionHeading>{typeof output.text === "string" ? "Plain text output" : "Extracted fields"}</SectionHeading>
            <pre style={codeFrameStyle}>{typeof output.text === "string" ? output.text : JSON.stringify(output.fields ?? output, null, 2)}</pre>
          </>
        )}

        {!error && block.kind === "translate" && output && (
          <TranslateView output={output as unknown as TranslateOutput} />
        )}

        {!error && block.kind === "agree" && output && (
          <AgreementTable output={output as unknown as AgreementOutput} blocks={blocks} />
        )}

        {!error && !output && (
          <p style={{ fontSize: 13.5, color: colors.textMuted, margin: 0, lineHeight: 1.5 }}>
            {status === "running"
              ? graphState.detail?.[block.id] ?? "This step is running. Its output will appear here when it finishes."
              : status === "skipped"
                ? "This step was skipped because an earlier step it depends on failed."
                : "Run the pipeline to see this step's output."}
          </p>
        )}
      </div>
    </aside>
  );
}

function SectionHeading({ children }: { children: React.ReactNode }) {
  return <h3 style={{ margin: "0 0 8px", fontSize: 13, fontWeight: 700 }}>{children}</h3>;
}

function TranslateView({ output }: { output: TranslateOutput }) {
  const status = output.translation_error
    ? `Translation failed (${output.translation_error}), so the original fields are passed on unchanged.`
    : output.translated
      ? "Non-Latin text was translated into English, and names were transliterated into Latin script. Drug names, doses and abbreviations are kept as written."
      : "This extraction was already in Latin script, so it passes through without translation.";
  return (
    <div>
      <p
        style={{
          margin: "0 0 16px",
          fontSize: 13.5,
          lineHeight: 1.55,
          color: output.translation_error ? colors.status.error : colors.textMuted,
        }}
      >
        {status}
      </p>
      {output.translated && (
        <>
          <SectionHeading>Original</SectionHeading>
          <pre style={{ ...codeFrameStyle, marginBottom: 16 }}>
            {JSON.stringify(output.original_fields, null, 2)}
          </pre>
          <SectionHeading>English</SectionHeading>
        </>
      )}
      <pre style={codeFrameStyle}>{JSON.stringify(output.fields, null, 2)}</pre>
      {output.lexicon && output.lexicon.length > 0 && (
        <>
          <div style={{ marginTop: 22 }}><SectionHeading>Drug names checked against the lexicon</SectionHeading></div>
          <table style={{ ...tableStyle, marginBottom: 16 }}>
            <thead>
              <tr>
                <th style={thStyle}>As read</th>
                <th style={thStyle}>Matched to</th>
                <th style={{ ...thStyle, textAlign: "right" }}>Score</th>
              </tr>
            </thead>
            <tbody>
              {output.lexicon.map((m, i) => (
                <tr key={i}>
                  <td style={tdStyle}>{m.read_as}</td>
                  <td style={{ ...tdStyle, color: m.matched ? colors.text : colors.status.error }}>
                    {m.matched ?? "Unmatched, left as read"}
                  </td>
                  <td style={{ ...tdStyle, textAlign: "right", color: colors.textMuted }}>
                    {m.score != null ? Math.round(m.score) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Agreement table, set like a results table in a paper: horizontal rules
// only, grouped rows, a numbered caption and footnotes.

interface FieldName {
  section: string;
  label: string;
  /** Dose/frequency rows sit indented under their medication. */
  indent: boolean;
}

const SCALAR_LABELS: Record<string, [string, string]> = {
  "patient.name": ["Patient", "Name"],
  "patient.age": ["Patient", "Age"],
  "vitals.bp": ["Vitals", "Blood pressure"],
  "vitals.pulse": ["Vitals", "Pulse"],
};

const LIST_SECTIONS: Record<string, string> = {
  conditions: "Conditions",
  medications: "Medications",
  "vitals.other": "Vitals",
  allergies: "Allergies",
};

function humanizeField(field: string): FieldName {
  if (SCALAR_LABELS[field]) {
    const [section, label] = SCALAR_LABELS[field];
    return { section, label, indent: false };
  }
  const m = field.match(/^(.*?)\[(.*)\](?:\.(dose|frequency))?$/);
  if (m) {
    const [, list, item, attr] = m;
    const section = LIST_SECTIONS[list] ?? list;
    if (attr) return { section, label: attr === "dose" ? "Dose" : "Frequency", indent: true };
    return { section, label: item, indent: false };
  }
  return { section: "Other", label: field, indent: false };
}

const VERDICT_TEXT: Record<AgreementRow["level"], string> = {
  agree: "Agree",
  majority: "Majority",
  conflict: "Conflict",
};

const CAUSE_COLORS: Record<string, string> = {
  translation_changed: "#5e5ce6",
  unrecognized_drug: "#c93400",
  missed_by_readers: "#0071e3",
  numbers_differ: "#af52de",
  script_differs: "#30b0c7",
  spelling_differs: "#86868b",
  different_reading: "#d70015",
};

function CauseBreakdown({
  summary, active, onSelect, rows,
}: {
  summary: Record<string, number>;
  active: string | null;
  onSelect: (cause: string | null) => void;
  rows: AgreementRow[];
}) {
  const disagreeing = rows.filter((r) => r.level !== "agree").length;
  const activeRow = rows.find((r) => r.diagnosis?.cause === active);
  return (
    <div style={{ margin: "0 0 20px", padding: "14px 16px", background: colors.surfaceRaised, borderRadius: 12 }}>
      <p style={{ margin: "0 0 10px", fontSize: 13.5, fontWeight: 600 }}>
        Why {disagreeing} {disagreeing === 1 ? "field disagrees" : "fields disagree"}
      </p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        <button onClick={() => onSelect(null)} style={causeChip(active === null, colors.text)}>All</button>
        {Object.entries(summary).map(([cause, count]) => (
          <button key={cause} onClick={() => onSelect(cause)} style={causeChip(active === cause, CAUSE_COLORS[cause] ?? colors.text)}>
            {rows.find((r) => r.diagnosis?.cause === cause)?.diagnosis?.label ?? cause} · {count}
          </button>
        ))}
      </div>
      {active && activeRow?.diagnosis && (
        <p style={{ margin: "10px 0 0", fontSize: 12.5, color: colors.textMuted, lineHeight: 1.5 }}>
          {activeRow.diagnosis.explanation}
        </p>
      )}
    </div>
  );
}

function causeChip(on: boolean, color: string): CSSProperties {
  return {
    fontSize: 12.5,
    fontWeight: 600,
    color: on ? "#ffffff" : color,
    background: on ? color : colors.surface,
    border: `0.5px solid ${on ? color : colors.borderStrong}`,
    borderRadius: 999,
    padding: "5px 12px",
    cursor: "pointer",
  };
}

function AgreementTable({ output, blocks }: { output: AgreementOutput; blocks: BlockMeta[] }) {
  const excluded = Object.entries(output.excluded);
  const anyTranslated = Object.values(output.translated ?? {}).some(Boolean);
  const sourceName = (id: string) =>
    sourceLabel(id, blocks);
  const [cause, setCause] = useState<string | null>(null);
  const visibleRows = output.rows.filter((r) => cause === null || r.diagnosis?.cause === cause);

  // Group rows by section, keeping the backend's order.
  const groups: { section: string; rows: { row: AgreementRow; name: FieldName }[] }[] = [];
  for (const row of visibleRows) {
    const name = humanizeField(row.field);
    const last = groups[groups.length - 1];
    if (last && last.section === name.section) last.rows.push({ row, name });
    else groups.push({ section: name.section, rows: [{ row, name }] });
  }

  return (
    <div>
      <p style={{ margin: "0 0 18px", fontSize: 13.5, lineHeight: 1.6, color: colors.textMuted, maxWidth: 680 }}>
        Each column is one model extraction of the same page, differing only in what it read: text
        from an OCR engine, or the photo itself. For every field, each extraction votes for a
        value or for “not found”. Agreement can include shared errors. Verify fields against the
        source, including fields on which the models agree.
      </p>

      {output.note && <p style={{ ...captionStyle, color: colors.status.error }}>{output.note}</p>}
      {excluded.length > 0 && (
        <p style={{ ...captionStyle, marginTop: 0, marginBottom: 12, color: colors.status.error }}>
          Left out of the comparison:{" "}
          {excluded.map(([id, why]) => `${sourceName(id)} (${why})`).join("; ")}.
        </p>
      )}

      {Object.keys(output.diagnosis_summary ?? {}).length > 0 && (
        <CauseBreakdown summary={output.diagnosis_summary ?? {}} active={cause} onSelect={setCause} rows={output.rows} />
      )}
      {output.rows.length > 0 && (
        <figure style={{ margin: 0 }}>
          <figcaption style={{ fontSize: 13.5, lineHeight: 1.5, marginBottom: 10 }}>
            <strong>Table 1.</strong> Field-level agreement across {output.sources.length} extraction
            paths.{" "}
            <span style={{ color: colors.textMuted }}>
              {output.summary.agree} agree, {output.summary.majority} majority,{" "}
              {output.summary.conflict} conflict.
            </span>
          </figcaption>

          <table style={tableStyle}>
            <thead>
              <tr style={{ borderTop: `1.5px solid ${colors.text}`, borderBottom: `1px solid ${colors.text}` }}>
                <th style={thStyle}>Field</th>
                {output.sources.map((src) => (
                  <th key={src} style={thStyle}>
                    {sourceName(src)}
                    {output.translated?.[src] && <sup style={{ color: colors.accent }}>†</sup>}
                  </th>
                ))}
                <th style={thStyle}>Verdict</th>
                <th style={{ ...thStyle, textAlign: "right" }}>
                  <i>H</i>
                </th>
              </tr>
            </thead>
            <tbody>
              {groups.map((group, gi) => (
                <Fragment key={`${group.section}-${gi}`}>
                  <tr>
                    <td
                      colSpan={output.sources.length + 3}
                      style={{
                        padding: gi === 0 ? "10px 10px 4px" : "16px 10px 4px",
                        fontSize: 12,
                        fontWeight: 700,
                        color: colors.textMuted,
                      }}
                    >
                      {group.section}
                    </td>
                  </tr>
                  {group.rows.map(({ row, name }) => (
                    <AgreementTableRow key={row.field} row={row} name={name} sources={output.sources} />
                  ))}
                </Fragment>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ borderTop: `1.5px solid ${colors.text}` }}>
                <td colSpan={output.sources.length + 3} />
              </tr>
            </tfoot>
          </table>

          <div style={{ ...captionStyle, marginTop: 4 }}>
            <p style={{ margin: "0 0 4px" }}>
              <i>H</i> is the normalized entropy of the votes: 0 when every extraction agrees, 1 when
              they are evenly split. Dose and frequency are compared only among extractions that found
              that medication; “n/a” marks the rest.
            </p>
            {anyTranslated && (
              <p style={{ margin: "0 0 4px" }}>
                <span style={{ color: colors.accent }}>†</span> Translated to English
                before comparison.
              </p>
            )}
            {output.before_translation && (
              <p style={{ margin: 0 }}>
                Without translation: {output.before_translation.agree} agree,{" "}
                {output.before_translation.majority} majority, {output.before_translation.conflict}{" "}
                conflict.
              </p>
            )}
          </div>
        </figure>
      )}
    </div>
  );
}

function AgreementTableRow({
  row,
  name,
  sources,
}: {
  row: AgreementRow;
  name: FieldName;
  sources: string[];
}) {
  const hue = agreementColors[row.level];
  return (
    <tr>
      <td
        style={{
          ...tdStyle,
          paddingLeft: name.indent ? 26 : 10,
          color: name.indent ? colors.textMuted : colors.text,
          fontWeight: name.indent ? 400 : 600,
        }}
      >
        {name.label}
      </td>
      {sources.map((src) => {
        if (!(src in row.values)) {
          return (
            <td key={src} style={{ ...tdStyle, color: colors.borderStrong }} title="Not compared">
              n/a
            </td>
          );
        }
        const value = row.values[src];
        const dissent = value !== null && !row.in_consensus[src] && row.level !== "agree";
        return (
          <td
            key={src}
            style={{
              ...tdStyle,
              color: value === null ? colors.borderStrong : dissent ? hue : colors.text,
            }}
            title={value === null ? "Not found by this extraction" : undefined}
          >
            {value ?? "—"}
          </td>
        );
      })}
      <td style={{ ...tdStyle, whiteSpace: "nowrap" }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: hue, fontWeight: 600 }}>
          <span aria-hidden style={{ width: 7, height: 7, borderRadius: "50%", background: hue }} />
          {VERDICT_TEXT[row.level]}
        </span>
        <span style={{ color: colors.textMuted, marginLeft: 6 }}>
          {row.support}/{row.n}
        </span>
        {row.level !== "agree" && row.diagnosis && (
          <div
            title={row.diagnosis.detail || row.diagnosis.explanation}
            style={{ fontSize: 11.5, color: CAUSE_COLORS[row.diagnosis.cause] ?? colors.textMuted, marginTop: 2, whiteSpace: "normal" }}
          >
            {row.diagnosis.label}
          </div>
        )}
      </td>
      <td style={{ ...tdStyle, textAlign: "right", color: colors.textMuted }}>{row.entropy.toFixed(2)}</td>
    </tr>
  );
}

const tableStyle: CSSProperties = {
  width: "100%",
  borderCollapse: "collapse",
  fontSize: 13,
  fontVariantNumeric: "tabular-nums",
};

const thStyle: CSSProperties = {
  textAlign: "left",
  fontWeight: 700,
  color: colors.text,
  padding: "9px 10px",
  verticalAlign: "bottom",
};

const tdStyle: CSSProperties = {
  padding: "6px 10px",
  verticalAlign: "top",
  lineHeight: 1.45,
  wordBreak: "break-word",
};

const captionStyle: CSSProperties = {
  marginTop: 10,
  fontSize: 12.5,
  lineHeight: 1.55,
  color: colors.textMuted,
};

const closeButtonStyle: CSSProperties = {
  fontFamily: fonts.sans,
  fontSize: 13,
  fontWeight: 600,
  color: colors.text,
  background: colors.surface,
  border: `1px solid ${colors.borderStrong}`,
  borderRadius: 8,
  padding: "6px 14px",
  cursor: "pointer",
  flexShrink: 0,
};

const codeFrameStyle: CSSProperties = {
  margin: 0,
  fontFamily: fonts.mono,
  fontSize: 12.5,
  lineHeight: 1.65,
  color: colors.text,
  textAlign: "left",
  whiteSpace: "pre-wrap",
  wordBreak: "break-word",
  background: colors.canvas,
  border: `1px solid ${colors.border}`,
  borderRadius: 8,
  padding: "14px 16px",
};

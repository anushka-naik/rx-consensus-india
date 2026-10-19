import type { OutputPreset } from './api';

export function parseTemplate(text: string): Record<string, unknown> {
  if (text.length > 20000) throw new Error('Template must be smaller than 20,000 characters.');
  const template = JSON.parse(text);
  if (!template || Array.isArray(template) || typeof template !== 'object' || !Object.keys(template).length) {
    throw new Error('Use a non-empty JSON object as the template.');
  }
  if ('error' in template) throw new Error('The top-level key “error” is reserved for pipeline errors.');
  function check(value: unknown, depth: number) {
    if (depth > 10) throw new Error('Template nesting must not exceed 10 levels.');
    if (Array.isArray(value)) {
      if (value.length !== 1) throw new Error('Each list needs one example item, such as [null] or [{"name": null}].');
      check(value[0], depth + 1);
    } else if (value !== null && typeof value === 'object') {
      Object.values(value).forEach(v => check(v, depth + 1));
    }
  }
  check(template, 0);
  return template;
}

interface Props {
  enabled: boolean; onEnabled: (enabled: boolean) => void; text: string; onText: (text: string) => void;
  presets: OutputPreset[]; busy: boolean; error: string | null;
}
export function OutputSettings({ enabled, onEnabled, text, onText, presets, busy, error }: Props) {
  const current = presets.find(p => {
    try { return JSON.stringify(p.template) === JSON.stringify(JSON.parse(text)); } catch { return false; }
  });
  return <section className="output-config" aria-label="Output configuration">
    <div className="output-config-top">
      <label><input type="checkbox" checked={enabled} disabled={busy} onChange={e => onEnabled(e.target.checked)} />Structured output</label>
      <span className="small muted">{enabled ? `${current?.label ?? 'Custom template'} · JSON` : 'Plain text · no JSON formatting or field agreement'}</span>
      <span className="small muted output-next-run">Changes apply to the next run.</span>
    </div>
    <details>
      <summary>{enabled ? 'Choose or edit output template' : 'View output template (enable structured output to edit)'}</summary>
      <div className="template-editor">
        <div>
          <label>Template preset<select value={current?.id ?? 'custom'} disabled={busy || !enabled} onChange={e => {
            const preset = presets.find(p => p.id === e.target.value);
            if (preset) onText(JSON.stringify(preset.template, null, 2));
          }}><option value="custom">Custom template</option>{presets.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
          <p className="small muted">Edit the JSON shape to add, rename, or remove fields. Use <code>null</code> for text that may be missing. Each list needs one example item; use <code>[null]</code> for a list of strings.</p>
          <p className="small muted">Example numbers and booleans set those value types. Example values describe the structure and are never supplied as facts.</p>
          <button disabled={busy || !enabled || !presets.length} onClick={() => onText(JSON.stringify(presets[0].template, null, 2))}>Reset to full clinical record</button>
        </div>
        <div><label htmlFor="output-template">JSON output template</label><textarea id="output-template" spellCheck={false} value={text} disabled={busy || !enabled} onChange={e => onText(e.target.value)} />
          {enabled && error ? <p role="alert" className="error-text small">{error}</p> : <p className="small good-text">{enabled ? 'Template ready. Extraction is constrained to this shape.' : 'Template retained for when structured output is enabled.'}</p>}
        </div>
      </div>
    </details>
    {enabled && error && <p role="alert" className="error-text small">Fix the output template before running: {error}</p>}
  </section>;
}

import { useEffect, useRef, useState } from 'react';
import type { OutputPreset } from './api';
import { changeFieldKind, fieldsFromTemplate, newField, templateFromFields, type FieldKind, type OutputField, parseTemplate } from './outputFields';

interface Props {
  enabled: boolean; text: string; presets: OutputPreset[]; busy: boolean;
  initialFields?: OutputField[] | null;
  onSave: (enabled: boolean, text: string, fields: OutputField[]) => void; onClose: () => void;
}
const TYPES: { value: FieldKind; label: string }[] = [
  { value: 'text', label: 'Text' }, { value: 'number', label: 'Number' },
  { value: 'boolean', label: 'Yes / no' }, { value: 'list', label: 'List of text' },
  { value: 'group', label: 'Group of fields' }, { value: 'records', label: 'Repeating group' },
];
export function OutputSettings({ enabled, text, presets, busy, initialFields, onSave, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const builder = useRef<HTMLFieldSetElement>(null);
  const [customSelected, setCustomSelected] = useState(false);
  const [draftEnabled, setDraftEnabled] = useState(enabled);
  const [raw, setRaw] = useState(text);
  const [mode, setMode] = useState<'fields' | 'json'>('fields');
  const jsonBaseline = useRef<string | null>(null);
  const [originalFields] = useState<OutputField[]>(() => {
    if (initialFields) return initialFields;
    try { return fieldsFromTemplate(parseTemplate(text)); } catch { return []; }
  });
  const [fields, setFields] = useState(originalFields);
  let validation: string | null = null;
  let draftText = raw;
  try {
    if (mode === 'fields') draftText = JSON.stringify(templateFromFields(fields), null, 2);
    parseTemplate(draftText);
  } catch (error) { validation = error instanceof Error ? error.message : String(error); }
  const current = presets.find(preset => {
    try { return JSON.stringify(preset.template) === JSON.stringify(JSON.parse(draftText)); } catch { return false; }
  });
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => { if (element.open) element.close(); };
  }, []);
  function switchMode(next: 'fields' | 'json') {
    if (next === mode || validation) return;
    if (next === 'json') { setRaw(draftText); jsonBaseline.current = draftText; }
    else if (raw !== jsonBaseline.current) setFields(fieldsFromTemplate(parseTemplate(raw)));
    setMode(next);
  }
  function preset(id: string) {
    if (id === 'custom') {
      // Customize the current template rather than silently clearing its fields.
      if (mode === 'json' && !validation && raw !== jsonBaseline.current) {
        setFields(fieldsFromTemplate(parseTemplate(raw)));
      }
      setCustomSelected(true);
      setMode('fields');
      requestAnimationFrame(() => builder.current?.querySelector<HTMLInputElement>('.field-name-input')?.focus());
      return;
    }
    const selected = presets.find(item => item.id === id);
    if (!selected) return;
    setCustomSelected(false);
    const json = JSON.stringify(selected.template, null, 2);
    setFields(fieldsFromTemplate(selected.template)); setRaw(json);
    if (mode === 'json') jsonBaseline.current = json;
  }
  return <dialog ref={dialog} className="output-dialog" aria-labelledby="output-dialog-title" aria-describedby="output-dialog-description"
    onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="output-dialog-panel">
      <header className="output-dialog-header"><div><span className="eyebrow">Output configuration</span><h2 id="output-dialog-title">Choose what to extract</h2><p id="output-dialog-description">Build your fields here. Changes apply to your next run.</p></div><button className="icon-button" onClick={onClose} aria-label="Close output settings">×</button></header>
      <div className="output-dialog-body">
        <label className="output-mode-toggle"><span><strong>Structured output</strong><small>{draftEnabled ? 'Extract named fields in a consistent format.' : 'Return a plain-text transcription.'}</small></span><input role="switch" type="checkbox" checked={draftEnabled} disabled={busy} onChange={event => setDraftEnabled(event.target.checked)} /></label>
        {!draftEnabled && <p className="output-mode-note">Your field template is retained. Translation and field agreement are available with structured output.</p>}
        <fieldset ref={builder} disabled={busy || !draftEnabled} className="output-builder">
          <div className="builder-toolbar"><label>Start with a template<select value={customSelected ? 'custom' : current?.id ?? 'custom'} onChange={event => preset(event.target.value)}><option value="custom">Custom fields</option>{presets.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label><div className="builder-mode" role="group" aria-label="Template editor"><button type="button" aria-pressed={mode === 'fields'} disabled={mode === 'json' && Boolean(validation)} onClick={() => switchMode('fields')}>Fields</button><button type="button" aria-pressed={mode === 'json'} disabled={mode === 'fields' && Boolean(validation)} onClick={() => switchMode('json')}>Custom JSON</button></div></div>
          {mode === 'fields' ? <><p className="small muted">{customSelected ? 'Customize the current fields or use + Add field to create your own. ' : 'Toggle fields to include them. '}Use groups for related fields and repeating groups for items such as medications.</p><FieldList fields={fields} onChange={setFields} /><button type="button" className="add-output-field" onClick={() => setFields(previous => [...previous, newField()])}>+ Add field</button></> : <><label className="json-editor-label" htmlFor="output-template">Custom JSON template</label><textarea id="output-template" className="output-json-editor" spellCheck={false} value={raw} onChange={event => setRaw(event.target.value)} /><p className="small muted">Use null for text, 0 for numbers, false for yes/no, and one example item per list. Example values define types and are never treated as source facts.</p></>}
        </fieldset>
        {draftEnabled && validation && <p role="alert" className="error-text small">{validation}</p>}
      </div>
      <footer className="output-dialog-footer"><span className="small muted">{draftEnabled ? 'Fields without source evidence remain empty.' : 'Plain text selected.'}</span><button onClick={onClose}>Cancel</button><button className="primary" disabled={busy || (draftEnabled && Boolean(validation))} onClick={() => { onSave(draftEnabled, validation ? text : draftText, validation ? originalFields : mode === 'fields' || raw === jsonBaseline.current ? fields : fieldsFromTemplate(parseTemplate(raw))); onClose(); }}>Save settings</button></footer>
    </div>
  </dialog>;
}
function FieldList({ fields, onChange, depth = 0 }: { fields: OutputField[]; onChange: (fields: OutputField[]) => void; depth?: number }) {
  function update(id: string, value: OutputField) { onChange(fields.map(field => field.id === id ? value : field)); }
  return <div className="output-field-list">{fields.map(field => <div key={field.id} className={`output-field ${field.enabled ? '' : 'field-disabled'}`}>
    <div className="output-field-row"><input type="checkbox" checked={field.enabled} aria-label={`Include ${field.name || 'unnamed field'}`} onChange={event => update(field.id, { ...field, enabled: event.target.checked })} /><input className="field-name-input" value={field.name} placeholder="Field name" aria-label="Field name" onChange={event => update(field.id, { ...field, name: event.target.value })} /><select aria-label={`Type for ${field.name || 'unnamed field'}`} value={field.kind} onChange={event => update(field.id, changeFieldKind(field, event.target.value as FieldKind))}>{TYPES.map(type => <option key={type.value} value={type.value}>{type.label}</option>)}{field.kind === 'custom' && <option value="custom">Custom JSON type</option>}</select><button type="button" className="icon-button remove-field" aria-label={`Remove ${field.name || 'unnamed field'}`} onClick={() => onChange(fields.filter(item => item.id !== field.id))}>×</button></div>
    {(field.kind === 'group' || field.kind === 'records') && <details className="output-field-children"><summary>{field.kind === 'records' ? 'Fields in each item' : 'Fields in this group'} · {field.children.filter(child => child.enabled).length}</summary><FieldList fields={field.children} depth={depth + 1} onChange={children => update(field.id, { ...field, children })} /><button type="button" disabled={depth >= 8} className="add-child-field" onClick={() => update(field.id, { ...field, children: [...field.children, newField()] })}>+ Add field to {field.name || 'group'}</button></details>}
    {field.kind === 'custom' && <p className="small muted custom-field-note">This field’s existing shape is preserved. Edit it in Custom JSON for more control.</p>}
  </div>)}</div>;
}

import { useEffect, useState } from 'react';
import type { BlockMeta, SampleMeta } from '../api';
import { PipelineGraph, type GraphState } from '../PipelineGraph';
import { CLEAN, isDegraded, transformImage, type Perturbation } from '../experiments';
import { sourceEnabled, sourcesFrom, type Source } from '../sources';

interface Props {
  blocks: BlockMeta[]; visibleBlocks: BlockMeta[]; enabled: Set<string>; busy: boolean; graph: GraphState;
  onToggle: (id: string) => void; onSetEnabled: (ids: string[], on: boolean) => void; onInspect: (id: string) => void;
  samples: SampleMeta[]; sample: string | null; file: File | null; source: string | null;
  onSample: (name: string) => void; onFile: (file: File | null) => void;
  useCache: boolean; onUseCache: (v: boolean) => void;
  settings: Perturbation; onSettings: (p: Perturbation) => void;
  structured: boolean; fieldCount: number; templateError: string | null; onEditSchema: () => void;
}

const CONTROLS: { key: keyof Perturbation; label: string; min: number; max: number; suffix: string }[] = [
  { key: 'blur', label: 'Blur', min: 0, max: 8, suffix: ' px' },
  { key: 'shadow', label: 'Shadow', min: 0, max: 90, suffix: '%' },
  { key: 'rotation', label: 'Rotation', min: -20, max: 20, suffix: '°' },
  { key: 'quality', label: 'JPEG quality', min: 10, max: 100, suffix: '%' },
  { key: 'occlusion', label: 'Hidden band', min: 0, max: 40, suffix: '%' },
];
const CONDITIONS: { label: string; value: Perturbation }[] = [
  { label: 'Clean', value: CLEAN },
  { label: 'Phone photo', value: { ...CLEAN, blur: 2, shadow: 45, rotation: 7, quality: 65 } },
  { label: 'Hard case', value: { ...CLEAN, blur: 4, shadow: 70, quality: 35, occlusion: 12 } },
];
const same = (a: Perturbation, b: Perturbation) => (Object.keys(a) as (keyof Perturbation)[]).every(k => a[k] === b[k]);

export function SetupView(p: Props) {
  const sources = sourcesFrom(p.blocks);
  const active = sources.filter(s => sourceEnabled(s, p.enabled));
  const preview = usePreview(p.source, p.settings);
  const setSources = (chosen: Source[]) => {
    p.onSetEnabled(sources.flatMap(s => s.blockIds), false);
    p.onSetEnabled(['condition', 'agreement', ...chosen.flatMap(s => s.blockIds)], true);
  };
  const toggleSource = (s: Source) => {
    const on = sourceEnabled(s, p.enabled);
    p.onSetEnabled(on ? s.blockIds : ['condition', 'agreement', ...s.blockIds], !on);
  };
  const statusOf = (s: Source) => {
    const ids = s.blockIds;
    if (ids.some(id => p.graph.error[id])) return { text: 'Failed', cls: 'bad' };
    if (ids.some(id => p.graph.status[id] === 'running')) return { text: 'Running', cls: 'live' };
    if (ids.every(id => p.graph.status[id] === 'done')) return { text: ids.every(id => p.graph.cached[id]) ? 'Done · cached' : 'Done', cls: 'good' };
    return null;
  };

  return <div className="view setup-view">
    <div className="setup-grid">
      <section className="panel document-panel" data-demo="page">
        <header className="panel-head"><span className="step-tag">1.1</span><h2>Document</h2></header>
        <div className="doc-controls">
          <label className="field-label">Sample page
            <select disabled={p.busy} value={p.file ? '' : p.sample ?? ''} onChange={e => { p.onFile(null); p.onSample(e.target.value); }}>
              {p.file && <option value="">{p.file.name} (uploaded)</option>}
              {p.samples.map(s => <option key={s.name} value={s.name}>{s.name.replace(/\.(png|jpe?g)$/i, '')}{s.has_truth ? ' · answer key' : ''}{s.cached_blocks === s.total_blocks ? ' · cached' : ''}</option>)}
            </select>
          </label>
          <label className={`button upload ${p.busy ? 'disabled' : ''}`}>
            <input disabled={p.busy} type="file" accept="image/png,image/jpeg" onChange={e => p.onFile(e.target.files?.[0] ?? null)} />
            Upload a photo…
          </label>
        </div>
        {!p.file && p.samples.find(s => s.name === p.sample)?.scenario && <p className="scenario"><b>Scenario.</b> {p.samples.find(s => s.name === p.sample)?.scenario}</p>}
        <figure className="doc-figure">
          {preview.url ? <img src={preview.url} alt="Pipeline input" /> : <div className="doc-empty">{preview.pending ? 'Rendering…' : 'No page selected'}</div>}
          <figcaption><b>Input.</b> {isDegraded(p.settings) ? 'Degraded copy of the page — the pipeline reads exactly these pixels.' : 'Page as supplied, before conditioning.'}</figcaption>
        </figure>
        <label className="check"><input type="checkbox" checked={p.useCache} disabled={p.busy} onChange={e => p.onUseCache(e.target.checked)} />
          <span>Replay cached results<small>Off = recompute every step live (≈1 min per model call).</small></span></label>
      </section>

      <div className="setup-right">
        <section className="panel" data-demo="presets">
          <header className="panel-head"><span className="step-tag">1.2</span><h2>Reading paths</h2>
            <div className="seg">
              <button disabled={p.busy} onClick={() => setSources(sources)}>All</button>
              <button disabled={p.busy} onClick={() => setSources(sources.filter(s => s.kind === 'photo'))}>Vision models</button>
              <button disabled={p.busy} onClick={() => setSources(sources.filter(s => s.kind === 'text'))}>OCR paths</button>
            </div>
          </header>
          <p className="lede">Each path reads the page independently and casts one vote per field. Paths through OCR share the MedGemma extractor, so their votes are not independent.</p>
          <table className="data-table paths-table">
            <thead><tr><th /><th>Path</th><th>1 · Recognition</th><th>2 · Extraction</th><th>3 · Translation</th><th>Weight</th><th>Status</th></tr></thead>
            <tbody>{sources.map(s => {
              const on = sourceEnabled(s, p.enabled); const st = statusOf(s);
              return <tr key={s.id} className={on ? '' : 'off'}>
                <td><input type="checkbox" aria-label={`Use ${s.label}`} checked={on} disabled={p.busy} onChange={() => toggleSource(s)} /></td>
                <td><b>{s.label}</b><small>{s.kind === 'photo' ? 'Vision model' : 'OCR → LLM'}</small></td>
                <td>{s.recognizer}</td><td>{s.extractor}</td><td>{s.translator}</td>
                <td className="num">1</td>
                <td>{st ? <span className={`tag ${st.cls}`}>{st.text}</span> : <span className="muted">—</span>}</td>
              </tr>;
            })}</tbody>
          </table>
          <p className="foot">{active.length} of {sources.length} paths selected. {active.length < 2 && <b className="warn-text">Consensus needs at least two paths.</b>}</p>
        </section>

        <section className="panel" data-demo="stress">
          <header className="panel-head"><span className="step-tag">1.3</span><h2>Input condition</h2>
            <div className="seg">{CONDITIONS.map(c => <button key={c.label} className={same(c.value, p.settings) ? 'on' : ''} disabled={p.busy} onClick={() => p.onSettings(c.value)}>{c.label}</button>)}</div>
          </header>
          <p className="lede">Degrade the photo on purpose to see which fields survive. Compare runs in Experiments.</p>
          <div className="sliders">{CONTROLS.map(c => <label key={c.key} className="slider">
            <span>{c.label}<output>{p.settings[c.key]}{c.suffix}</output></span>
            <input type="range" min={c.min} max={c.max} value={p.settings[c.key]} disabled={p.busy} onChange={e => p.onSettings({ ...p.settings, [c.key]: Number(e.target.value) })} />
          </label>)}</div>
        </section>

        <section className="panel schema-panel">
          <header className="panel-head"><span className="step-tag">1.4</span><h2>Output schema</h2>
            <button disabled={p.busy} onClick={p.onEditSchema}>Edit schema…</button></header>
          <p className="lede">{p.templateError ? <b className="bad-text">Schema is invalid: {p.templateError}</b>
            : p.structured ? <>Extractors fill a JSON template with <b>{p.fieldCount} fields</b>. Consensus compares those fields.</>
            : <>Plain-text mode: extractors return free text, so translation and consensus are skipped.</>}</p>
        </section>
      </div>
    </div>

    <section className="panel graph-panel" data-demo="graph">
      <header className="panel-head"><span className="step-tag">Fig. 1</span><h2>Execution graph</h2><span className="muted small">Live status. Click any step to inspect its raw output; toggle a step to exclude it.</span></header>
      <div className="graph-canvas"><PipelineGraph blocks={p.visibleBlocks} enabledBlocks={p.enabled} onToggle={p.onToggle} graphState={p.graph} onNodeClick={p.onInspect} /></div>
    </section>
  </div>;
}

/** The exact pixels the pipeline will read: the page itself, or a degraded copy. */
function usePreview(source: string | null, settings: Perturbation) {
  const degraded = isDegraded(settings);
  const [rendered, setRendered] = useState<{ key: string; url: string } | null>(null);
  const key = `${source}|${JSON.stringify(settings)}`;
  useEffect(() => {
    if (!source || !degraded) return;
    let alive = true; let made: string | undefined;
    const t = setTimeout(() => transformImage(source, settings).then(blob => {
      if (!alive) return; made = URL.createObjectURL(blob); setRendered({ key, url: made });
    }).catch(() => undefined), 160);
    return () => { alive = false; clearTimeout(t); if (made) URL.revokeObjectURL(made); };
  }, [source, settings, degraded, key]);
  if (!source) return { url: null, pending: false };
  if (!degraded) return { url: source, pending: false };
  return rendered?.key === key ? { url: rendered.url, pending: false } : { url: null, pending: true };
}

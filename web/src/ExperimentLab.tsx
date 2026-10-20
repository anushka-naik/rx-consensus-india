import { useEffect, useState, type ReactNode } from 'react';
import { CLEAN, transformImage, isDegraded, type Perturbation } from './experiments';

interface Props {
  source: string | null; settings: Perturbation; onChange: (p: Perturbation) => void;
  running: boolean; onRun: () => void; onBaseline: () => void; results: ReactNode; runDisabled: boolean;
}
const controls: { key: keyof Perturbation; label: string; min: number; max: number; suffix: string }[] = [
  { key: 'blur', label: 'Blur', min: 0, max: 8, suffix: ' px' },
  { key: 'shadow', label: 'Shadow', min: 0, max: 90, suffix: '%' },
  { key: 'rotation', label: 'Rotation', min: -20, max: 20, suffix: '°' },
  { key: 'quality', label: 'JPEG quality', min: 10, max: 100, suffix: '%' },
  { key: 'occlusion', label: 'Hidden center band', min: 0, max: 40, suffix: '%' },
];
export function ExperimentLab({ source, settings, onChange, running, onRun, onBaseline, results, runDisabled }: Props) {
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  useEffect(() => {
    let active = true; let url: string | undefined;
    setPreview(null); setError(''); setPending(Boolean(source));
    const timer = setTimeout(() => {
      if (!source) return;
      if (!isDegraded(settings)) { setPreview(source); setPending(false); return; }
      transformImage(source, settings).then(blob => {
        if (active) { url = URL.createObjectURL(blob); setPreview(url); setPending(false); }
      }).catch(e => { if (active) { setError(String(e)); setPending(false); } });
    }, 160);
    return () => { active = false; clearTimeout(timer); if (url) URL.revokeObjectURL(url); };
  }, [source, settings]);
  return <><div className="lab-layout">
    <section className="lab-card controls-card" data-demo="stress">
      <span className="eyebrow">01 / Stress test</span>
      <h2>How far can you push it?</h2>
      <p className="muted">Alter the photograph, then measure what the pipeline loses. Every run uses the actual edited pixels.</p>
      <div className="preset-row">
        <button onClick={() => onChange(CLEAN)} disabled={running}>Clean</button>
        <button onClick={() => onChange({ ...CLEAN, blur: 2, shadow: 45, rotation: 7, quality: 65 })} disabled={running}>Phone photo</button>
        <button onClick={() => onChange({ ...CLEAN, blur: 4, shadow: 70, quality: 35, occlusion: 12 })} disabled={running}>Hard case</button>
      </div>
      {controls.map(c => <label className="range-field" key={c.key}>
        <span>{c.label}<output>{settings[c.key]}{c.suffix}</output></span>
        <input type="range" min={c.min} max={c.max} value={settings[c.key]} disabled={running} onChange={e => onChange({ ...settings, [c.key]: Number(e.target.value) })} />
      </label>)}
      <div className="stack-actions">
        <button className="primary" disabled={!source || running || pending || Boolean(error) || runDisabled} onClick={onRun}>{running ? 'Running experiment…' : 'Run this variation →'}</button>
        <button disabled={!source || running || runDisabled} onClick={onBaseline}>Run clean baseline</button>
      </div>
      <a className="result-jump" href="#stress-output">View run output ↓</a>
      <p className="small muted">Keep the same branches enabled when comparing runs. Altered images have their own cache entries.</p>
    </section>
    <section className="lab-card preview-card">
      <div className="section-top"><div><span className="eyebrow">Input preview</span><h3>{isDegraded(settings) ? 'Controlled degradation' : 'Original conditions'}</h3></div><span className="pill">{pending ? 'Rendering…' : 'Before conditioning'}</span></div>
      {error && <p role="alert" className="error-text">{error}</p>}
      {source ? <div className="image-compare">
        <figure><figcaption>Original</figcaption><img src={source} alt="Original prescription" /></figure>
        <figure><figcaption>Experiment input</figcaption>{preview ? <img src={preview} alt="Prescription with selected image degradations" /> : <p className="muted">Rendering preview…</p>}</figure>
      </div> : <div className="empty-state"><span className="empty-symbol">↗</span><h3>Start with a page</h3><p>Upload a prescription or choose a demo sample above.</p></div>}
    </section>
  </div>{results}</>;
}

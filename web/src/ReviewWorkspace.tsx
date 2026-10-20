import { useEffect, useRef, useState, type PointerEvent } from 'react';
import type { GraphState } from './PipelineGraph';
import { sourceLabel } from './blockCopy';
import type { BlockMeta } from './api';
import { accepts, agreementFrom, candidate, cropImage, downloadJSON, evidenceBoxes, matchesEvidence, score, type Experiment, type Region, type Review } from './experiments';

interface Props {
  state: GraphState; blocks: BlockMeta[]; experiment: Experiment | undefined; threshold: number; onThreshold: (n: number) => void;
  onReview: (field: string, review: Review) => void; onRetry: (blob: Blob, field: string, region: Region) => void;
  retryState: GraphState | null; retryRunning: boolean; retryField: string | null;
}
export function ReviewWorkspace({ state, blocks, experiment, threshold, onThreshold, onReview, onRetry, retryState, retryRunning, retryField }: Props) {
  const agreement = agreementFrom(state);
  const [selected, setSelected] = useState<string | null>(null);
  const [source, setSource] = useState('ocr_doctr');
  const [value, setValue] = useState('');
  const [region, setRegion] = useState<Region | null>(null);
  const [cropError, setCropError] = useState('');
  const row = agreement?.rows.find(r => r.field === selected) ?? agreement?.rows[0];
  const reviewed = row ? experiment?.reviews[row.field] : undefined;
  useEffect(() => { setValue(reviewed?.value ?? (row ? candidate(row) : '')); setRegion(null); setCropError(''); }, [row?.field, experiment?.id, reviewed?.value]);
  const condition = state.output.condition as { conditioned_image_png_base64?: string } | undefined;
  const image = condition?.conditioned_image_png_base64 ? `data:image/png;base64,${condition.conditioned_image_png_base64}` : null;
  const boxes = evidenceBoxes(state, source).filter(box => matchesEvidence(box.text, row));
  const ocr = state.output[source] as { text?: string } | undefined;
  const rows = agreement?.rows ?? [];
  const accepted = rows.filter(r => accepts(r, threshold));
  const checkedAccepted = accepted.filter(r => experiment?.reviews[r.field]);
  const correctAccepted = checkedAccepted.filter(r => experiment?.reviews[r.field]?.decision === 'correct');
  const retryOutput = agreementFrom(retryState ?? { status: {}, output: {}, error: {}, cached: {} });
  function review(decision: Review['decision']) {
    if (!row) return;
    onReview(row.field, { decision, value: decision === 'corrected' ? value : candidate(row), original: row.consensus, at: new Date().toISOString() });
  }
  async function retry() {
    if (!region || !image || !row) return;
    setCropError('');
    try { onRetry(await cropImage(image, region), row.field, region); } catch (e) { setCropError(String(e)); }
  }
  if (!agreement || !rows.length) return <div className="lab-card empty-state"><span className="empty-symbol">◎</span><h2>Evidence before acceptance</h2><p>Run at least two extraction paths with translation and field agreement enabled.</p><p className="small muted">The review workspace fills with real field votes, OCR evidence, and uncertainty after a run.</p></div>;
  return <div className="review-layout">
    <section className="lab-card field-list">
      <span className="eyebrow">02 / Review policy</span><p className="small muted">{experiment?.page ?? "Run in progress"}</p><h2>Trust, inspect, decide.</h2>
      <label className="range-field"><span>Minimum agreement score<output>{threshold.toFixed(2)}</output></span><input type="range" min="0" max="1" step="0.05" value={threshold} onChange={e => onThreshold(Number(e.target.value))} /></label>
      <div className="mini-stats"><div><strong>{accepted.length}/{rows.length}</strong><span>policy accepts</span></div><div><strong>{rows.length - accepted.length}</strong><span>need review</span></div><div><strong>{checkedAccepted.length ? `${Math.round(correctAccepted.length / checkedAccepted.length * 100)}%` : '—'}</strong><span>accepted accuracy*</span></div></div>
      <p className="small muted">Score = 1 − vote entropy, not a calibrated probability. Conflicts always need review. *Accuracy uses {checkedAccepted.length} manually labeled accepted fields.</p>
      <div className="field-buttons">{rows.map(r => <button key={r.field} className={`field-button ${row?.field === r.field ? 'selected' : ''}`} onClick={() => setSelected(r.field)}>
        <span className={`verdict-dot ${r.level}`} /><span><b>{r.field}</b><small>{r.consensus ?? 'No consensus'} · {r.support}/{r.n} votes</small></span><span className="field-score">{experiment?.reviews[r.field] ? '✓' : score(r).toFixed(2)}</span>
      </button>)}</div>
      <button disabled={!experiment} onClick={() => downloadJSON(`review-${experiment?.id}.json`, { experiment, threshold, acceptedFields: accepted.map(r => r.field), note: 'Research review export; not a FHIR bundle. Corrections are separate from original predictions.' })}>Export review & audit trail</button>
    </section>
    <section className="lab-card evidence-card">
      <div className="section-top"><div><span className="eyebrow">Field evidence</span><h3>{row?.field}</h3></div><span className={`pill ${row && accepts(row, threshold) ? 'good' : 'warn'}`}>{row && accepts(row, threshold) ? 'Policy accepts' : 'Needs review'}</span></div>
      <div className="source-votes">{row && Object.entries(row.values).map(([src, v]) => <div key={src}><span>{sourceLabel(src, blocks)}</span><strong>{v ?? 'Not found'}</strong></div>)}</div>
      <div className="evidence-toolbar"><label>OCR overlay <select value={source} onChange={e => { setSource(e.target.value); setRegion(null); }}><option value="ocr_doctr">docTR · Latin</option><option value="ocr_easyocr_hindi">EasyOCR · Devanagari</option></select></label><span className="small muted">{boxes.length} candidate text matches</span></div>
      <p className="small muted">Highlights match extracted text to OCR boxes; they are candidate evidence, not verified attribution. Direct-image extraction has no box attribution. If a saved EasyOCR result has no boxes, rerun with saved results off. Drag on the page to select a retry crop.</p>
      {image ? <CropSelector key={experiment?.id} image={image} boxes={boxes} region={region} onRegion={setRegion} /> : <p className="muted">Conditioned image unavailable.</p>}
      <details className="ocr-details"><summary>Inspect full OCR text</summary><pre>{ocr?.text || 'No OCR text available for this branch.'}</pre></details>
      <div className="retry-bar"><div><strong>Targeted second reading</strong><p className="small muted">Rerun enabled branches on a 2× crop. The original record stays available for comparison.</p></div><button className="primary" disabled={!region || region.w < .005 || region.h < .005 || retryRunning || !experiment} onClick={retry}>{retryRunning ? 'Reading crop…' : 'Read selected crop'}</button></div>
      {cropError && <p role="alert" className="error-text">{cropError}</p>}
      {retryState && <div className="retry-results"><h4>Crop reading · {retryField}</h4>
        {retryRunning && <p className="muted">Running {Object.entries(retryState.status).filter(([, s]) => s === 'running').map(([id]) => id).join(', ') || 'pipeline'}…</p>}
        {Object.entries(retryState.error).map(([id, message]) => <p className="error-text small" key={id}>{id}: {message}</p>)}
        {retryOutput?.rows.map(r => <p key={r.field}><b>{r.field}</b> {r.consensus ?? 'Unresolved'} <span className="small muted">({r.support}/{r.n})</span></p>)}
        {!retryRunning && !retryOutput?.rows.length && <p className="muted">No comparable crop fields. Inspect failures or expand the crop to include more context.</p>}
      </div>}
      <div className="review-decision"><h4>Human decision</h4><p className="small muted">Label the proposed value against the page or known ground truth. For a conflict, the proposed value is the first non-empty reading.</p>
        <label className="correction-label">Proposed / corrected value<input value={value} onChange={e => setValue(e.target.value)} /></label>
        <div className="preset-row" data-demo="review"><button disabled={!experiment} onClick={() => review('correct')}>Original is correct</button><button disabled={!experiment} onClick={() => review('incorrect')}>Original is wrong</button><button className="primary" disabled={!experiment || !value.trim()} onClick={() => review('corrected')}>Save correction</button></div>
        {reviewed && <p className="small good-text">Recorded: {reviewed.decision}{reviewed.decision === 'corrected' ? ` → ${reviewed.value}` : ''}. Original extraction is preserved.</p>}
      </div>
    </section>
  </div>;
}
function CropSelector({ image, boxes, region, onRegion }: { image: string; boxes: Region[]; region: Region | null; onRegion: (r: Region) => void }) {
  const start = useRef<{ x: number; y: number } | null>(null);
  function position(e: PointerEvent<HTMLDivElement>) {
    const bounds = e.currentTarget.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (e.clientX - bounds.left) / bounds.width)), y: Math.max(0, Math.min(1, (e.clientY - bounds.top) / bounds.height)) };
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    if (!start.current) return;
    const p = position(e); const a = start.current;
    onRegion({ x: Math.min(a.x, p.x), y: Math.min(a.y, p.y), w: Math.abs(p.x - a.x), h: Math.abs(p.y - a.y) });
  }
  return <div className="evidence-image" onPointerDown={e => { start.current = position(e); e.currentTarget.setPointerCapture(e.pointerId); onRegion({ ...start.current, w: 0, h: 0 }); }} onPointerMove={move} onPointerUp={e => { move(e); start.current = null; }} onPointerCancel={() => { start.current = null; }}>
    <img src={image} alt="Conditioned prescription with candidate OCR matches; drag to select a crop" draggable={false} />
    {boxes.map((b, i) => <span key={i} className="evidence-box" style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }} />)}
    {region && <span className="crop-box" style={{ left: `${region.x * 100}%`, top: `${region.y * 100}%`, width: `${region.w * 100}%`, height: `${region.h * 100}%` }} />}
    <button className="select-page" onPointerDown={e => e.stopPropagation()} onClick={() => onRegion({ x: 0, y: 0, w: 1, h: 1 })}>Select whole page</button>
  </div>;
}

export function PolicyCurve({ experiment }: { experiment: Experiment | undefined }) {
  const rows = experiment?.agreement?.rows ?? [];
  if (!rows.length) return <p className="muted small">Complete a run to see the coverage curve. Label fields in Review to measure accepted accuracy.</p>;
  const points = Array.from({ length: 21 }, (_, i) => {
    const threshold = i / 20, accepted = rows.filter(r => accepts(r, threshold));
    const labeled = accepted.filter(r => experiment?.reviews[r.field]);
    const accuracy = labeled.length ? labeled.filter(r => experiment?.reviews[r.field]?.decision === 'correct').length / labeled.length : null;
    return { threshold, coverage: accepted.length / rows.length, accuracy, labeled: labeled.length };
  });
  return <div><svg viewBox="0 0 560 180" role="img" aria-label="Policy threshold versus accepted field coverage and manually labeled accuracy" className="policy-chart">
    {[0, .5, 1].map(v => <g key={v}><line x1="40" x2="530" y1={140 - v * 110} y2={140 - v * 110} stroke="#e5e5ea" /><text x="8" y={144 - v * 110} fontSize="11" fill="#6e6e73">{v * 100}%</text></g>)}
    <polyline points={points.map(p => `${40 + p.threshold * 490},${140 - p.coverage * 110}`).join(' ')} fill="none" stroke="#0071e3" strokeWidth="2.5" />
    {points.filter(p => p.accuracy !== null).map(p => <circle key={p.threshold} cx={40 + p.threshold * 490} cy={140 - p.accuracy! * 110} r="3" fill="#248a3d"><title>Threshold {p.threshold.toFixed(2)}: {Math.round(p.accuracy! * 100)}% correct among {p.labeled} labeled accepted fields</title></circle>)}
    <text x="40" y="165" fontSize="11" fill="#6e6e73">0 · permissive</text><text x="430" y="165" fontSize="11" fill="#6e6e73">1 · strict threshold</text>
  </svg><p className="small muted"><span className="legend indigo" />Accepted coverage <span className="legend teal" />Accuracy among manually labeled accepted fields. Unlabeled predictions are excluded from accuracy.</p></div>;
}

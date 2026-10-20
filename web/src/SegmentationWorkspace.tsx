import { useEffect, useRef, useState, type PointerEvent } from 'react';
import type { LineExtraction, LineOutputSnapshot } from './LineOutput';
import { downloadJSON, isDegraded, transformImage, type Perturbation } from './experiments';

interface Reading { text: string; confidence: number; variant: string }
interface Line extends Reading {
  id: string; bbox: number[]; alternatives: Reading[]; needs_review: boolean;
  status: string; error?: string; engine: string;
}
interface Page { recognizer: string; lines: Line[]; dimensions: number[]; text: string; note: string }
interface Edit { text: string; reviewed: boolean }
interface Metric { cer: number; wer: number; normalization: string }
interface Audit { at: string; line: string; action: string; value: unknown }
interface Props {
  source: string | null; sourceName: string; settings: Perturbation; template: Record<string, unknown> | null;
  onOutput: (output: LineOutputSnapshot | null) => void; onShowOutput: () => void;
  structured: boolean; templateError: string | null; busy: boolean; onBusy: (value: boolean) => void;
}
async function post(path: string, body: FormData | object) {
  const response = await fetch(`/api/segmentation/${path}`, body instanceof FormData
    ? { method: 'POST', body }
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail));
  return result;
}

export function SegmentationWorkspace({ source, sourceName, settings, template, structured, templateError, busy, onBusy, onOutput, onShowOutput }: Props) {
  const [page, setPage] = useState<Page | null>(null);
  const [snapshot, setSnapshot] = useState<Blob | null>(null);
  const [image, setImage] = useState<string | null>(null);
  const [recognizer, setRecognizer] = useState('easyocr_hi');
  const [model, setModel] = useState('qwen');
  const [modified, setModified] = useState(false);
  const [inputNote, setInputNote] = useState('Original image');
  const [selected, setSelected] = useState<string | null>(null);
  const [box, setBox] = useState<number[] | null>(null);
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [audit, setAudit] = useState<Audit[]>([]);
  const [error, setError] = useState('');
  const [activity, setActivity] = useState('');
  const [fields, setFields] = useState<LineExtraction | null>(null);
  const [reference, setReference] = useState('');
  const [baseline, setBaseline] = useState('');
  const [metrics, setMetrics] = useState<{ segmented: Metric; baseline?: Metric } | null>(null);
  const drag = useRef<number[] | null>(null);
  const line = page?.lines.find(item => item.id === selected);
  const edit = line ? edits[line.id] ?? { text: line.text, reviewed: false } : undefined;
  const transcript = page?.lines.map(item => (edits[item.id]?.text ?? item.text) || `[unreadable:${item.id}]`).join('\n') ?? '';
  const originalTranscript = page?.lines.map(item => item.text || `[unreadable:${item.id}]`).join('\n') ?? '';
  const included = page?.lines.filter(item => edits[item.id]?.reviewed && edits[item.id]?.text.trim()) ?? [];
  useEffect(() => {
    if (!snapshot) { setImage(null); return; }
    const url = URL.createObjectURL(snapshot); setImage(url);
    return () => URL.revokeObjectURL(url);
  }, [snapshot]);
  useEffect(() => {
    onOutput(page ? { transcript, inputNote, recognizer: page.recognizer, reviewed: included.length, total: page.lines.length, extraction: fields } : null);
  }, [page, transcript, inputNote, included.length, fields, onOutput]);
  async function extract(policy: 'reviewed' | 'draft') {
    if (!page) return;
    await task('Extracting fields from ordered line text…', async () => {
      setFields(null);
      const result = await post('extract', {
        lines: page.lines.map(item => ({ id: item.id, bbox: item.bbox, text: edits[item.id]?.text ?? item.text, reviewed: edits[item.id]?.reviewed ?? false })),
        template, model, policy,
      }) as LineExtraction;
      setFields(result); onShowOutput();
    });
  }
  function log(id: string, action: string, value: unknown) {
    setAudit(prev => [...prev, { at: new Date().toISOString(), line: id, action, value }]);
  }
  async function task(label: string, action: () => Promise<void>) {
    if (busy) return;
    setError(''); setActivity(label); onBusy(true);
    try { await action(); } catch (e) { setError(String(e)); }
    finally { setActivity(''); onBusy(false); }
  }
  async function read() {
    if (!source) return;
    await task('Detecting lines and reading crops locally…', async () => {
      const blob = modified && isDegraded(settings) ? await transformImage(source, settings) : await (await fetch(source)).blob();
      const form = new FormData(); form.append('image', blob, 'page.png'); form.append('recognizer', recognizer);
      const result = await post('read', form) as Page;
      setPage(result); setSnapshot(blob); setEdits({}); setAudit([]); setFields(null); setMetrics(null);
      setSelected(result.lines[0]?.id ?? null); setBox(result.lines[0]?.bbox ?? null);
      setInputNote(`${sourceName} · ${modified && isDegraded(settings) ? `Stress settings: ${JSON.stringify(settings)}` : 'Original image · no simulated degradation'}`);
    });
  }
  function select(item: Line) { setSelected(item.id); setBox(item.bbox); }
  function update(value: Edit) {
    if (!line) return;
    setEdits(prev => ({ ...prev, [line.id]: value })); setFields(null);
    log(line.id, 'manual_review', value);
  }
  async function retry(add: boolean) {
    if (!snapshot || !box || !page || (!line && !add)) return;
    const current = line;
    await task('Reading selected region with original and contrast variants…', async () => {
      const form = new FormData(); form.append('image', snapshot, 'page.png'); form.append('recognizer', page.recognizer); form.append('region', JSON.stringify(box));
      const result = await post('read', form) as Page;
      const next = { ...result.lines[0], id: add ? `M${Date.now()}` : current!.id };
      if (next.status === 'error') throw new Error(next.error ?? 'Crop recognition failed.');
      // Keep every earlier prediction in the audit export; retries require fresh review.
      log(next.id, add ? 'add_region' : 'retry', { previous: current, result: next });
      setPage(prev => prev && ({ ...prev, lines: add ? [...prev.lines, next] : prev.lines.map(item => item.id === next.id ? next : item) }));
      setEdits(prev => ({ ...prev, [next.id]: { text: next.text, reviewed: false } }));
      setSelected(next.id); setBox(next.bbox); setFields(null); setMetrics(null);
    });
  }
  function move(offset: number) {
    if (!page || !line) return;
    const lines = [...page.lines]; const index = lines.findIndex(item => item.id === line.id); const next = index + offset;
    if (next < 0 || next >= lines.length) return;
    [lines[index], lines[next]] = [lines[next], lines[index]];
    setPage({ ...page, lines }); setFields(null); setMetrics(null); log(line.id, 'reading_order', lines.map(item => item.id));
  }
  function point(e: PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect(); const [h, w] = page!.dimensions;
    return [Math.round(Math.max(0, Math.min(w, (e.clientX - rect.left) / rect.width * w))), Math.round(Math.max(0, Math.min(h, (e.clientY - rect.top) / rect.height * h)))];
  }
  function dragBox(e: PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    const p = point(e), a = drag.current;
    setBox([Math.min(a[0], p[0]), Math.min(a[1], p[1]), Math.max(a[0], p[0]), Math.max(a[1], p[1])]);
  }
  const validBox = box && box[2] - box[0] > 2 && box[3] - box[1] > 2;
  return <section className="lab-card segmentation-workspace">
    <div className="section-top"><div><span className="eyebrow">Line recognition experiment</span><h2>Read locally. Reconstruct with evidence.</h2></div><div className="preset-row"><button disabled={!source || busy} className="primary" data-demo="lines" onClick={read}>Detect & read lines</button><button disabled={!page || busy} onClick={() => downloadJSON('line-reading.json', { page: { ...page, text: originalTranscript }, initialTranscript: page?.text, edits, transcript, audit, inputNote, fields, reference, baseline, metrics })}>Export evidence</button></div></div>
    <details className="line-reading-help"><summary>How line reading works</summary><p className="small muted">Script-specific recognition · original image coordinates. Padded lines retain context; low-scoring lines get one contrast retry. No model silently rewrites the transcript. The model extracts fields from ordered OCR text and coordinates, rather than rereading the full-page image. Review still matters: good boxes do not guarantee correct characters.</p></details>
    <div className="line-run-options"><label>Recognizer for the next run <select disabled={busy} value={recognizer} onChange={e => setRecognizer(e.target.value)}><option value="easyocr_hi">Hindi / Devanagari · EasyOCR</option><option value="doctr_latin">English / Latin · docTR</option></select></label>
    <label className="cache-toggle"><input type="checkbox" disabled={busy} checked={modified} onChange={e => setModified(e.target.checked)} />Apply current Stress test settings to the next line run</label></div>
    {activity && <p role="status">{activity} Large pages may take a few minutes.</p>}
    {error && <p className="error-text" role="alert">{error}</p>}
    {!page && <p className="muted">Upload or choose a page above, then detect its lines. You can inspect, correct, reorder, and retry individual regions.</p>}
    {page && <>
      <p className="small muted">{inputNote} · {page.recognizer} · {page.lines.length} regions · {included.length} reviewed and included. Scores are not calibrated probabilities. Check for missed lines and incorrect merges.</p>
      {!page.lines.length && <p>No text regions detected. Drag a region on the page and add it manually.</p>}
      <div className="segmentation-layout">
        <div>
          {image && <div className="evidence-image segmentation-image" onPointerDown={e => { if (busy) return; drag.current = point(e); e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove={dragBox} onPointerUp={e => { dragBox(e); drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
            <img src={image} alt="Page with detected line regions; drag to adjust a crop" draggable={false} />
            {page.lines.map(item => <button key={item.id} disabled={busy} className={`line-overlay ${item.id === selected ? 'selected' : ''}`} aria-label={`Select ${item.id}`} onPointerDown={e => e.stopPropagation()} onClick={() => select(item)} style={{ left: `${item.bbox[0] / page.dimensions[1] * 100}%`, top: `${item.bbox[1] / page.dimensions[0] * 100}%`, width: `${(item.bbox[2] - item.bbox[0]) / page.dimensions[1] * 100}%`, height: `${(item.bbox[3] - item.bbox[1]) / page.dimensions[0] * 100}%` }}><span>{item.id}</span></button>)}
            {box && <span className="crop-box" style={{ left: `${box[0] / page.dimensions[1] * 100}%`, top: `${box[1] / page.dimensions[0] * 100}%`, width: `${(box[2] - box[0]) / page.dimensions[1] * 100}%`, height: `${(box[3] - box[1]) / page.dimensions[0] * 100}%` }} />}
          </div>}
          <p className="small muted">Click a box to select a line. Drag to adjust its crop or add a missed region. Added regions appear last; use the order controls to place them.</p>
          <div className="preset-row"><button disabled={busy || !line || !validBox} onClick={() => retry(false)}>Retry selected crop</button><button disabled={busy || !validBox} onClick={() => retry(true)}>Add region as new line</button></div>
        </div>
        <div>
          <div className="segmentation-lines">{page.lines.map(item => <button className={`field-button ${item.id === selected ? 'selected' : ''}`} key={item.id} onClick={() => select(item)} disabled={busy}><span><b>{item.id} · {(item.confidence * 100).toFixed(0)}% engine score {edits[item.id]?.reviewed ? '· reviewed' : item.needs_review ? '· uncertain' : '· unreviewed'}</b><small>{edits[item.id]?.text ?? (item.text || '[unreadable]')}</small></span></button>)}</div>
          {line && edit && <div className="line-editor"><h3>{line.id} · {line.variant ?? line.status}</h3><div className="preset-row"><button disabled={busy || page.lines[0] === line} onClick={() => move(-1)}>Move earlier</button><button disabled={busy || page.lines.at(-1) === line} onClick={() => move(1)}>Move later</button></div>
            {line.error && <p className="error-text">{line.error}</p>}
            <label>Reviewed transcription<textarea maxLength={4000} disabled={busy} rows={3} value={edit.text} onChange={e => update({ text: e.target.value, reviewed: false })} /></label>
            <label className="cache-toggle"><input type="checkbox" disabled={busy || !edit.text.trim()} checked={edit.reviewed} onChange={e => update({ ...edit, reviewed: e.target.checked })} />Verified against the crop; include in structured extraction</label>
            <details><summary>Original OCR & alternatives</summary><pre>{JSON.stringify(line, null, 2)}</pre></details>
          </div>}
        </div>
      </div>
      <div className="segmentation-layout segmentation-bottom"><div><h3>Assembled transcript</h3><p className="small muted">All regions in reading order, including unreviewed text. Empty regions retain an unreadable marker. Corrections stay separate from OCR predictions.</p><pre>{transcript || 'No readable text.'}</pre>
        <label>Field extraction model <select value={model} disabled={busy} onChange={e => setModel(e.target.value)}><option value="qwen">Qwen2.5-VL · text input</option><option value="medgemma">MedGemma · text input</option></select></label>
        <div className="preset-row"><button disabled={busy || !page.lines.some(item => (edits[item.id]?.text ?? item.text).trim()) || !structured || Boolean(templateError)} onClick={() => extract('draft')}>Extract draft from all lines</button><button disabled={busy || !included.length || !structured || Boolean(templateError)} onClick={() => extract('reviewed')}>Extract from {included.length} reviewed lines</button><button onClick={onShowOutput}>Open Output →</button></div>
        <p className="small muted">Both models receive text, line IDs and coordinates. Draft mode includes unreviewed OCR. Reviewed mode includes only verified lines. Unsupported values are withheld; matching text still needs field review. Configure fields in Output settings above.</p>
        {!structured && <p className="small muted">Plain text is available in Output. Enable structured output to extract named fields.</p>}
        {templateError && <p className="error-text">{templateError}</p>}
        {fields !== null && <p role="status">Extraction ready in Output.</p>}
      </div><div><h3>Measure recognition quality</h3><p className="small muted">Compare the current OCR predictions, before manual corrections, with a known transcript. Failures remain as unreadable markers. CER/WER can exceed 100% when extra text is produced.</p>
        <label>Ground-truth transcript<textarea rows={4} maxLength={8000} disabled={busy} value={reference} onChange={e => { setReference(e.target.value); setMetrics(null); }} /></label>
        <label>Full-page baseline transcript (optional)<textarea rows={3} maxLength={8000} disabled={busy} value={baseline} onChange={e => { setBaseline(e.target.value); setMetrics(null); }} /></label>
        <button disabled={busy || !reference.trim() || originalTranscript.length > 8000} onClick={() => task('Comparing transcripts…', async () => {
          const segmented = await post('evaluate', { prediction: originalTranscript, reference }) as Metric;
          const comparison = baseline.trim() ? await post('evaluate', { prediction: baseline, reference }) as Metric : undefined;
          setMetrics({ segmented, baseline: comparison });
        })}>Measure CER / WER</button>
        {metrics && <><table><thead><tr><th>Reading</th><th>CER ↓</th><th>WER ↓</th></tr></thead><tbody>{Object.entries(metrics).map(([name, result]) => result && <tr key={name}><td>{name}</td><td>{(result.cer * 100).toFixed(1)}%</td><td>{(result.wer * 100).toFixed(1)}%</td></tr>)}</tbody></table><p className="small muted">{metrics.segmented.normalization}</p></>}
      </div></div>
    </>}
  </section>;
}

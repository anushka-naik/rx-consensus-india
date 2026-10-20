import { useEffect, useRef, useState } from 'react';
import { fetchBlocks, fetchOutputOptions, fetchSamples, startRun, streamEvents, type BlockMeta, type RunEvent, type RunInput, type SampleMeta, type OutputConfig, type OutputPreset } from './api';
import { PipelineGraph, defaultEnabledBlocks, type GraphState } from './PipelineGraph';
import { PhotoReaderPicker, photoReaders, textReaders } from './PhotoReaderPicker';
import { OutputPanel } from './OutputPanel';
import { ExperimentLab } from './ExperimentLab';
import { ReviewWorkspace } from './ReviewWorkspace';
import { ExperimentResults } from './ExperimentResults';
import { OutputSettings, parseTemplate } from './OutputSettings';
import { RunOutputs } from './RunOutputs';
import { SegmentationWorkspace } from './SegmentationWorkspace';
import { CLEAN, agreementFrom, isDegraded, transformImage, type Experiment, type Perturbation, type Region, type Review } from './experiments';

const EMPTY: GraphState = { status: {}, output: {}, error: {}, cached: {} };
type Tab = 'pipeline' | 'lab' | 'review' | 'results' | 'segments';
function reduceEvent(prev: GraphState, event: RunEvent): GraphState {
  if (!event.block_id || event.status === 'complete') return prev;
  const id = event.block_id;
  return {
    status: { ...prev.status, [id]: event.status as GraphState['status'][string] },
    detail: event.detail ? { ...prev.detail, [id]: event.detail } : prev.detail,
    failureDetails: event.error_code ? { ...prev.failureDetails, [id]: {
      code: event.error_code, partialOutput: event.partial_output ?? '', inference: event.inference ?? [],
    } } : prev.failureDetails,
    output: event.output !== undefined ? { ...prev.output, [id]: event.output } : prev.output,
    error: event.error ? { ...prev.error, [id]: event.error } : prev.error,
    cached: event.cached !== undefined ? { ...prev.cached, [id]: event.cached } : prev.cached,
  };
}
export default function App() {
  const [blocks, setBlocks] = useState<BlockMeta[]>([]);
  const [enabled, setEnabled] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [samples, setSamples] = useState<SampleMeta[]>([]);
  const [sample, setSample] = useState<string | null>(null);
  const [useCache, setUseCache] = useState(true);
  const [structured, setStructured] = useState(true);
  const [templateText, setTemplateText] = useState('');
  const [outputPresets, setOutputPresets] = useState<OutputPreset[]>([]);
  let templateError: string | null = null;
  let parsedTemplate: Record<string, unknown> | null = null;
  if (structured) {
    try { parsedTemplate = parseTemplate(templateText); } catch (e) { templateError = String(e); }
  }
  const [graph, setGraph] = useState<GraphState>(EMPTY);
  const [running, setRunning] = useState(false);
  const [selectedBlock, setSelectedBlock] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('pipeline');
  const [settings, setSettings] = useState<Perturbation>(CLEAN);
  const [source, setSource] = useState<string | null>(null);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [threshold, setThreshold] = useState(.8);
  const [retryGraph, setRetryGraph] = useState<GraphState | null>(null);
  const [retryRunning, setRetryRunning] = useState(false);
  const [retryField, setRetryField] = useState<string | null>(null);
  const stream = useRef<EventSource | null>(null);
  const retryStream = useRef<EventSource | null>(null);
  const [segmentationBusy, setSegmentationBusy] = useState(false);
  const busy = running || retryRunning || segmentationBusy;
  const active = experiments.find(e => e.id === activeId);
  const agreement = agreementFrom(graph);
  const visibleBlocks = structured ? blocks : blocks.filter(b => !['translate', 'agree'].includes(b.kind));

  useEffect(() => {
    Promise.all([fetchBlocks(), fetchOutputOptions()]).then(([fetched, options]) => {
      setBlocks(fetched); setEnabled(defaultEnabledBlocks(fetched));
      setOutputPresets(options.presets); setTemplateText(JSON.stringify(options.default_template, null, 2));
    }).catch(e => setError(String(e)));
    return () => { stream.current?.close(); retryStream.current?.close(); };
  }, []);
  useEffect(() => {
    if (busy) return;
    fetchSamples().then(fetched => { setSamples(fetched); setSample(prev => fetched.some(s => s.name === prev) ? prev : fetched[0]?.name ?? null); }).catch(() => setSamples([]));
  }, [busy]);
  useEffect(() => {
    const url = file ? URL.createObjectURL(file) : sample ? `/api/samples/${encodeURIComponent(sample)}/image` : null;
    setSource(url);
    return () => { if (file && url) URL.revokeObjectURL(url); };
  }, [file, sample]);

  function toggle(id: string) {
    if (busy) return;
    setEnabled(prev => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  }
  function setBlocksEnabled(ids: string[], on: boolean) {
    if (busy) return;
    setEnabled(prev => { const next = new Set(prev); for (const id of ids) { if (on) next.add(id); else next.delete(id); } return next; });
  }
  function preset(all: boolean) {
    setEnabled(new Set(blocks.filter(b => all || !['ocr_easyocr_hindi', 'extract_medgemma_text_easyocr', 'translate_text_easyocr'].includes(b.id)).map(b => b.id)));
  }
  async function execute(input: RunInput, p: Perturbation, outputConfig: OutputConfig, retry?: { parent: string; field: string; region: Region }) {
    const startedAt = new Date().toISOString(); const start = performance.now();
    const selected = [...enabled].filter(id => outputConfig.structured || !['translate', 'agree'].includes(blocks.find(b => b.id === id)?.kind ?? ''));
    let state = EMPTY;
    const page = retry ? `${active?.page ?? 'Page'} · ${retry.field}` : file?.name ?? sample ?? 'Uploaded page';
    const setState = retry ? setRetryGraph : setGraph;
    const setBusy = retry ? setRetryRunning : setRunning;
    let completed = false;
    function finish() {
      if (completed) return; completed = true; setBusy(false);
      const failures = { ...state.error };
      for (const [blockId, output] of Object.entries(state.output)) {
        const result = output as { fields?: { error?: string }; translation_error?: string; error?: string };
        const message = result?.error ?? result?.fields?.error ?? result?.translation_error;
        if (message) failures[blockId] = message;
      }
      const record: Experiment = {
        id, page, outputConfig, outputs: Object.fromEntries(Object.entries(state.output).filter(([key]) => key !== 'condition')), startedAt, seconds: (performance.now() - start) / 1000, settings: { ...p }, enabled: selected,
        cached: Object.values(state.cached).filter(Boolean).length,
        completed: Object.values(state.status).filter(s => s === 'done').length,
        errors: Object.keys(failures).length, failures, failureDetails: state.failureDetails,
        extractions: Object.fromEntries(Object.entries(state.output).filter(([key]) => key.startsWith('extract_') || key.startsWith('translate_'))),
        agreement: agreementFrom(state), reviews: {}, reviewEvents: [], ...(retry ? { retryOf: retry.parent, retryField: retry.field, retryRegion: retry.region } : {}),
      };
      setExperiments(prev => [...prev, record]); if (!retry) setActiveId(id);
    }
    setError(null); setBusy(true); setState(EMPTY);
    const id = await startRun(input, selected, useCache, outputConfig).catch(e => { setBusy(false); throw e; });
    const connection = streamEvents(id, event => {
      setError(null);
      if (event.status === 'complete') { finish(); return; }
      state = reduceEvent(state, event); setState(state);
    }, () => setError('Connection interrupted. The event stream will reconnect automatically; completed steps are preserved.'));
    if (retry) retryStream.current = connection; else stream.current = connection;
  }
  async function run(p = settings) {
    if (busy || (!file && !sample) || !source || templateError) return;
    const outputConfig: OutputConfig = { structured, template: structured ? parsedTemplate : null };
    setRunning(true); setActiveId(null); setRetryGraph(null); setRetryField(null); setSelectedBlock(null); setError(null);
    try {
      let input: RunInput = file ? { file } : { sample: sample! };
      if (isDegraded(p)) {
        const blob = await transformImage(source, p);
        input = { file: new File([blob], 'experiment.jpg', { type: 'image/jpeg' }) };
      }
      await execute(input, p, outputConfig);
    } catch (e) { setError(String(e)); setRunning(false); }
  }
  async function retry(blob: Blob, field: string, region: Region) {
    if (!active || busy) return;
    setRetryField(field);
    try { await execute({ file: new File([blob], 'crop-retry.png', { type: 'image/png' }) }, active.settings, active.outputConfig ?? { structured, template: parsedTemplate }, { parent: active.id, field, region }); }
    catch (e) { setError(String(e)); setRetryRunning(false); }
  }
  function review(field: string, decision: Review) {
    setExperiments(prev => prev.map(e => e.id === activeId ? { ...e, reviews: { ...e.reviews, [field]: decision }, reviewEvents: [...e.reviewEvents, { field, review: decision }] } : e));
  }
  function useOcrBranches() {
    if (busy) return;
    setEnabled(new Set(['condition', 'ocr_doctr', 'ocr_easyocr_hindi']));
    setStructured(false);
    setTab('pipeline');
  }
  function stopWaiting() {
    stream.current?.close(); retryStream.current?.close();
    setRunning(false); setRetryRunning(false);
    setError('Stopped watching this run. Backend work may finish in the background; the interrupted run is excluded from experiment statistics.');
  }
  const completedSteps = Object.values((retryRunning ? retryGraph : graph)?.status ?? {}).filter(s => s === 'done').length;
  return <div className="app-shell">
    <header className="app-header">
      <div className="brand"><span className="brand-mark" aria-hidden>✳</span><div><span className="eyebrow">SPEC / Clinical document research</span><h1>Extraction lab<span className="research-tag">Experimental</span></h1></div></div>
      <div className="header-controls">
        {samples.length > 0 && <label className="page-picker">Page<select disabled={busy} value={file ? '' : sample ?? ''} onChange={e => { setSample(e.target.value || null); setFile(null); }}>{file && <option value="">{file.name}</option>}{samples.map(s => <option key={s.name} value={s.name}>{s.name}{s.cached_blocks === s.total_blocks ? ' · default template saved' : ''}</option>)}</select></label>}
        <label className={`upload-button ${busy ? 'disabled' : ''}`}><input disabled={busy} type="file" accept="image/png,image/jpeg" onChange={e => setFile(e.target.files?.[0] ?? null)} />{file ? file.name : 'Upload photo'}</label>
        <label className="cache-toggle"><input type="checkbox" checked={useCache} disabled={busy} onChange={e => setUseCache(e.target.checked)} />Use saved results</label>
        <button className="primary" onClick={() => run()} disabled={busy || !source || !blocks.length || Boolean(templateError)}>{running ? 'Running…' : 'Run pipeline →'}</button>
      </div>
    </header>
    <div className="research-context"><span className="live-dot" /><span>docTR + EasyOCR + direct vision</span><span className="context-divider" /><span>Shared MedGemma extractor · agreement is a hypothesis to test</span><span className="context-right">{(running || retryRunning) && <button className="stop-waiting" onClick={stopWaiting}>Stop waiting</button>}{segmentationBusy ? 'Reading line experiment…' : busy ? `${completedSteps} steps completed` : active ? `Last run · ${active.seconds.toFixed(1)}s` : 'Ready for a baseline'}</span></div>
    {blocks.length > 0 && <OutputSettings enabled={structured} onEnabled={setStructured} text={templateText} onText={setTemplateText} presets={outputPresets} busy={busy} error={templateError} />}
    <nav className="tab-bar" aria-label="Research workspace">
      {([['pipeline', 'Pipeline', '01'], ['lab', 'Stress test', '02'], ['review', 'Evidence & review', '03'], ['results', 'Experiments', '04'], ['segments', 'Line reading', '05']] as const).map(([id, label, number]) => <button key={id} className={tab === id ? 'active' : ''} aria-current={tab === id ? 'page' : undefined} onClick={() => { setTab(id); setSelectedBlock(null); }}><span>{number}</span>{label}{id === 'results' && experiments.length > 0 && <b className="count">{experiments.length}</b>}</button>)}
      <button className="variation-badge" onClick={() => setTab('lab')}>{isDegraded(settings) ? 'Modified input' : 'Clean input'} ↗</button>
    </nav>
    {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError(null)}>Dismiss</button></div>}
    {!blocks.length ? <main className="empty-state"><h2>{error ? 'Pipeline unavailable' : 'Connecting to the pipeline…'}</h2><p className="muted">Start the API on port 8000 and reload to connect.</p><button onClick={() => window.location.reload()}>Reload</button></main> : <>
      {tab === 'pipeline' && <main className="pipeline-view"><div className="pipeline-toolbar"><div><h2>One page, multiple readings.</h2><p className="muted">Toggle branches, inspect outputs, then test how agreement behaves under stress.</p></div><div className="preset-row"><button disabled={busy} onClick={useOcrBranches}>OCR only · Latin + Hindi</button><button disabled={busy} onClick={() => preset(false)}>Latin + vision</button><button disabled={busy} onClick={() => preset(true)}>All three paths</button><button disabled={!agreement} onClick={() => setTab('review')}>Inspect field evidence →</button></div></div><PhotoReaderPicker label="Read the photo with" readers={photoReaders(blocks)} enabledBlocks={enabled} onSetEnabled={setBlocksEnabled} busy={busy} /><PhotoReaderPicker label="Read the text with" readers={textReaders(blocks)} enabledBlocks={enabled} onSetEnabled={setBlocksEnabled} busy={busy} /><div className="graph-canvas"><PipelineGraph blocks={visibleBlocks} enabledBlocks={enabled} onToggle={toggle} graphState={graph} onNodeClick={setSelectedBlock} /></div><div className="pipeline-footer"><span>{enabled.size} blocks enabled · {completedSteps} completed</span><span>Review labels and crop retries are recorded in Experiments.</span></div></main>}
      {tab === 'lab' && <main className="workspace-content"><ExperimentLab source={source} settings={settings} onChange={setSettings} running={busy} runDisabled={Boolean(templateError)} onRun={() => run()} onBaseline={() => { setSettings(CLEAN); run(CLEAN); }} results={<RunOutputs state={graph} experiment={active} blocks={blocks} running={running} onReview={() => setTab('review')} onHistory={() => setTab('results')} onUseOcr={useOcrBranches} onBaseline={isDegraded(settings) && source && !templateError ? () => { setSettings(CLEAN); run(CLEAN); } : undefined} />} /></main>}
      {tab === 'review' && <main className="workspace-content">{active?.outputConfig?.structured === false ? <div className="lab-card empty-state"><h2>This run produced plain text.</h2><p>Field agreement and field review are available for structured JSON runs.</p><button onClick={() => setTab('lab')}>View plain text results →</button></div> : <ReviewWorkspace state={graph} blocks={blocks} experiment={active} threshold={threshold} onThreshold={setThreshold} onReview={review} onRetry={retry} retryState={retryGraph} retryRunning={retryRunning} retryField={retryField} />}</main>}
      <main className="workspace-content" style={{ display: tab === 'segments' ? undefined : 'none' }}><SegmentationWorkspace source={source} sourceName={file?.name ?? sample ?? 'Page'} settings={settings} structured={structured} template={parsedTemplate} templateError={templateError} busy={busy} onBusy={setSegmentationBusy} /></main>
      {tab === 'results' && <main className="workspace-content"><ExperimentResults experiments={experiments} active={active} /></main>}
    </>}
    <OutputPanel block={blocks.find(b => b.id === selectedBlock) ?? null} blocks={blocks} graphState={graph} onClose={() => setSelectedBlock(null)} />
  </div>;
}

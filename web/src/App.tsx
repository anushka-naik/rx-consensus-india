import { useEffect, useRef, useState } from 'react';
import { fetchBlocks, fetchOutputOptions, fetchSamples, startRun, streamEvents, type BlockMeta, type RunEvent, type RunInput, type SampleMeta, type OutputConfig, type OutputPreset } from './api';
import { PipelineGraph, defaultEnabledBlocks, type GraphState } from './PipelineGraph';
import { PhotoReaderPicker, photoReaders, textReaders } from './PhotoReaderPicker';
import { OutputPanel } from './OutputPanel';
import { ExperimentLab } from './ExperimentLab';
import { ReviewWorkspace } from './ReviewWorkspace';
import { ExperimentResults } from './ExperimentResults';
import { OutputSettings } from './OutputSettings';
import { countTemplateFields, parseTemplate, type OutputField } from './outputFields';
import { RunOutputs } from './RunOutputs';
import { LineOutput, type LineOutputSnapshot } from './LineOutput';
import { SegmentationWorkspace } from './SegmentationWorkspace';
import { DemoGuide, type DemoStep } from './DemoGuide';
import { CLEAN, agreementFrom, isDegraded, transformImage, type Experiment, type Perturbation, type Region, type Review } from './experiments';

const EMPTY: GraphState = { status: {}, output: {}, error: {}, cached: {} };
type Tab = 'pipeline' | 'lab' | 'review' | 'results' | 'segments' | 'output';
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
  const [outputFieldDefinitions, setOutputFieldDefinitions] = useState<OutputField[] | null>(null);
  const [outputPresets, setOutputPresets] = useState<OutputPreset[]>([]);
  let templateError: string | null = null;
  let parsedTemplate: Record<string, unknown> | null = null;
  if (structured) {
    try { parsedTemplate = parseTemplate(templateText); } catch (e) { templateError = String(e); }
  }
  const [graph, setGraph] = useState<GraphState>(EMPTY);
  const [running, setRunning] = useState(false);
  const [selectedBlock, setSelectedBlock] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('segments');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => window.innerWidth < 1000);
  const [outputSettingsOpen, setOutputSettingsOpen] = useState(false);
  const outputSettingsTrigger = useRef<HTMLButtonElement>(null);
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
  const [lineOutput, setLineOutput] = useState<LineOutputSnapshot | null>(null);
  const [segmentationBusy, setSegmentationBusy] = useState(false);
  const [demo, setDemo] = useState(() => {
    if (new URLSearchParams(window.location.search).has('demo')) return true;
    try { return localStorage.getItem('demo-guide') === 'on'; } catch { return false; }
  });
  const [demoMarks, setDemoMarks] = useState<Set<string>>(new Set());
  const mark = (key: string) => setDemoMarks(prev => prev.has(key) ? prev : new Set(prev).add(key));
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
  useEffect(() => { try { localStorage.setItem('demo-guide', demo ? 'on' : 'off'); } catch { /* storage unavailable */ } }, [demo]);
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
    mark('preset');
    const nonLatin = new Set(textReaders(blocks).filter(reader => reader.id !== 'ocr_doctr').flatMap(reader => reader.blockIds));
    setEnabled(new Set(blocks.filter(block => all || !nonLatin.has(block.id)).map(block => block.id)));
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
    mark('preset');
    setEnabled(new Set(['condition', 'ocr_doctr', 'ocr_easyocr_hindi']));
    setStructured(false);
    setTab('pipeline');
  }
  function stopWaiting() {
    stream.current?.close(); retryStream.current?.close();
    setRunning(false); setRetryRunning(false);
    setError('Stopped watching this run. Backend work may finish in the background; the interrupted run is excluded from experiment statistics.');
  }
  const fullRuns = experiments.filter(e => !e.retryOf);
  const demoSteps: DemoStep[] = [
    { id: 'page', target: 'page', title: 'Pick a page', done: demoMarks.has('page') || Boolean(file),
      doThis: 'Choose a sample from the Page dropdown, or upload a photo of a prescription.',
      say: 'This is a photographed handwritten clinical record. The goal is to turn it into structured fields.' },
    { id: 'preset', tab: 'pipeline', target: 'presets', title: 'Choose reading paths', done: demoMarks.has('preset'),
      doThis: 'Click "All reading paths" to enable all registered OCR and photo readers.',
      say: 'Each path reads the page independently. Comparing them tells us where the reading is uncertain.' },
    { id: 'run', tab: 'pipeline', target: 'run', title: 'Run the pipeline', done: fullRuns.length > 0,
      doThis: running ? 'Running. Watch the blocks light up as each stage finishes (cached pages take seconds).' : 'Click "Run pipeline →". Keep "Use saved results" on for a fast, cached replay.',
      say: 'The image is conditioned, then OCR and MedGemma extract fields, translate, and vote on agreement.' },
    { id: 'inspect', tab: 'pipeline', target: 'graph', title: 'Inspect a block', done: demoMarks.has('inspect'),
      doThis: 'Click any block in the graph (try "Field agreement") to open its raw output.',
      say: 'Every intermediate result is inspectable. Nothing is a black box.' },
    { id: 'stress', tab: 'lab', target: 'stress', title: 'Stress-test the photo', done: fullRuns.some(e => isDegraded(e.settings)),
      doThis: 'Click "Phone photo" (or drag the sliders), then "Run this variation →".',
      say: 'Real photos are blurry and shadowed. We degrade the image on purpose and measure what breaks.' },
    { id: 'review', tab: 'review', target: 'review', title: 'Review a field', done: experiments.some(e => e.reviewEvents.length > 0),
      doThis: 'Pick a field on the left, compare the votes, then mark it correct, wrong, or save a correction.',
      say: 'Low-agreement fields go to a human. Drag on the page to re-read just that crop at 2×.' },
    { id: 'results', tab: 'results', target: 'results', title: 'Compare experiments', done: demoMarks.has('tab-results'),
      doThis: 'Scroll through the run history, agreement, and the acceptance/coverage curve.',
      say: 'This is how we measure the trade-off between automating fields and sending them to review.' },
    { id: 'lines', tab: 'segments', target: 'lines', title: 'Line-by-line reading', done: demoMarks.has('lines'), optional: true,
      doThis: 'Click "Detect & read lines" to segment the page and recognise each line separately.',
      say: 'An alternative path: read line by line, verify each line, then extract only from reviewed text.' },
  ];
  const completedSteps = Object.values((retryRunning ? retryGraph : graph)?.status ?? {}).filter(s => s === 'done').length;
  const workspaces = [
    ['pipeline', 'Pipeline', '01', '⌘'], ['lab', 'Stress test', '02', '◈'],
    ['review', 'Evidence & review', '03', '◎'], ['results', 'Experiments', '04', '▤'],
    ['segments', 'Line reading', '05', '☷'], ['output', 'Output', '06', '⇥'],
  ] as const;
  const workspaceTitle = workspaces.find(([id]) => id === tab)?.[1];
  return <div className={`app-shell desktop-workspace ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
    <aside className="app-sidebar" aria-label="Workspace sidebar">
      <div className="sidebar-brand"><span className="brand-mark" aria-hidden>✳</span><div className="sidebar-label"><span className="eyebrow">SPEC</span><strong>Extraction lab</strong></div><button className="icon-button sidebar-collapse" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!sidebarCollapsed} onClick={() => setSidebarCollapsed(value => !value)}>{sidebarCollapsed ? '›' : '‹'}</button></div>
      <nav className="sidebar-nav" aria-label="Research workspace">
        {workspaces.map(([id, label, number, icon]) => <button key={id} data-demo={`tab-${id}`} title={label} className={tab === id ? 'active' : ''} aria-label={label} aria-current={tab === id ? 'page' : undefined} onClick={() => { mark(`tab-${id}`); setTab(id); setSelectedBlock(null); if (window.innerWidth < 760) setSidebarCollapsed(true); }}><span className="nav-symbol" aria-hidden>{icon}</span><span className="sidebar-label">{label}</span>{id === 'results' && experiments.length > 0 && <b className="count sidebar-label">{experiments.length}</b>}<span className="nav-number sidebar-label">{number}</span></button>)}
      </nav>
      <div className="sidebar-document">
        {sidebarCollapsed ? <button className="sidebar-page-shortcut" title="Choose a page" aria-label="Choose a page" onClick={() => setSidebarCollapsed(false)}>▧</button> : <>
          <span className="eyebrow">Document</span>
          {samples.length > 0 && <label className="page-picker" data-demo="page">Page<select disabled={busy} title={file?.name ?? sample ?? 'Choose a page'} value={file ? '' : sample ?? ''} onChange={event => { mark('page'); setSample(event.target.value || null); setFile(null); }}>{file && <option value="">{file.name}</option>}{samples.map(item => <option key={item.name} value={item.name}>{item.name}{item.cached_blocks === item.total_blocks ? ' · saved' : ''}</option>)}</select></label>}
          <label className={`upload-button ${busy ? 'disabled' : ''}`} title={file?.name ?? 'Upload photo'}><input disabled={busy} type="file" accept="image/png,image/jpeg" onChange={event => { setFile(event.target.files?.[0] ?? null); mark('page'); }} />↑ {file ? 'Replace photo' : 'Upload photo'}</label>
          <label className="cache-toggle"><input type="checkbox" checked={useCache} disabled={busy} onChange={event => setUseCache(event.target.checked)} />Use saved results</label>
          <button className="sidebar-input-state" onClick={() => setTab('lab')}>{isDegraded(settings) ? '◈ Modified input' : '○ Clean input'} <span>↗</span></button>
        </>}
      </div>
      <div className="sidebar-footer"><button className={`demo-toggle ${demo ? 'on' : ''}`} aria-label="Guided demo" aria-pressed={demo} onClick={() => { setSidebarCollapsed(false); setDemo(value => !value); }} title="Guided demo"><span aria-hidden>▷</span><span className="sidebar-label">Guided demo{demo ? ' · on' : ''}</span></button><p className="sidebar-label small muted">Experimental workspace<br />Agreement needs verification.</p></div>
    </aside>
    <div className="app-main">
      <header className="workspace-runbar">
        <div className="workspace-identity"><h1>{workspaceTitle}</h1><span title={file?.name ?? sample ?? 'Choose a document'}>{file?.name ?? sample ?? 'Choose a document'}</span></div>
        <div className="workspace-run-actions"><span className="run-status"><span className="live-dot" />{segmentationBusy ? 'Reading lines…' : busy ? `${completedSteps} completed` : active ? `${active.seconds.toFixed(1)}s last run` : 'Ready'}</span>
          {(running || retryRunning) && <button className="stop-waiting" onClick={stopWaiting}>Stop waiting</button>}
          <button ref={outputSettingsTrigger} className={`output-settings-trigger ${templateError ? 'has-error' : ''}`} onClick={() => setOutputSettingsOpen(true)} disabled={busy || !blocks.length} aria-haspopup="dialog"><span aria-hidden>⚙</span><span>{templateError ? 'Fix output fields' : structured ? `Output · ${countTemplateFields(parsedTemplate ?? {})} fields` : 'Output · Plain text'}</span></button>
          {tab !== 'segments' && tab !== 'output' && <button className="primary" data-demo="run" onClick={() => run()} disabled={busy || !source || !blocks.length || Boolean(templateError)}>{running ? 'Running…' : 'Run pipeline →'}</button>}
        </div>
      </header>
    {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError(null)}>Dismiss</button></div>}
    {!blocks.length ? <main className="empty-state"><h2>{error ? 'Pipeline unavailable' : 'Connecting to the pipeline…'}</h2><p className="muted">Start the API on port 8000 and reload to connect.</p><button onClick={() => window.location.reload()}>Reload</button></main> : <>
      {tab === 'pipeline' && <main className="pipeline-view"><div className="pipeline-toolbar"><div><h2>One page, multiple readings.</h2><p className="muted">Toggle branches, inspect outputs, then test how agreement behaves under stress.</p></div><div className="preset-row" data-demo="presets"><button disabled={busy} onClick={useOcrBranches}>OCR only · Latin + Hindi</button><button disabled={busy} onClick={() => preset(false)}>Latin + vision</button><button disabled={busy} onClick={() => preset(true)}>All reading paths</button><button disabled={!agreement} onClick={() => setTab('review')}>Inspect field evidence →</button></div></div><div className="reader-picker-row"><PhotoReaderPicker label="Read the photo with" readers={photoReaders(blocks)} enabledBlocks={enabled} onSetEnabled={setBlocksEnabled} busy={busy} /><PhotoReaderPicker label="Read the text with" readers={textReaders(blocks)} enabledBlocks={enabled} onSetEnabled={setBlocksEnabled} busy={busy} /></div><div className="graph-canvas" data-demo="graph"><PipelineGraph blocks={visibleBlocks} enabledBlocks={enabled} onToggle={toggle} graphState={graph} onNodeClick={id => { mark('inspect'); setSelectedBlock(id); }} /></div><div className="pipeline-footer"><span>{enabled.size} blocks enabled · {completedSteps} completed</span><span>Review labels and crop retries are recorded in Experiments.</span></div></main>}
      {tab === 'lab' && <main className="workspace-content"><ExperimentLab source={source} settings={settings} onChange={setSettings} running={busy} runDisabled={Boolean(templateError)} onRun={() => run()} onBaseline={() => { setSettings(CLEAN); run(CLEAN); }} results={<RunOutputs state={graph} experiment={active} blocks={blocks} running={running} onReview={() => setTab('review')} onHistory={() => setTab('results')} onUseOcr={useOcrBranches} onBaseline={isDegraded(settings) && source && !templateError ? () => { setSettings(CLEAN); run(CLEAN); } : undefined} />} /></main>}
      {tab === 'review' && <main className="workspace-content">{active?.outputConfig?.structured === false ? <div className="lab-card empty-state"><h2>This run produced plain text.</h2><p>Field agreement and field review are available for structured JSON runs.</p><button onClick={() => setTab('lab')}>View plain text results →</button></div> : <ReviewWorkspace state={graph} blocks={blocks} experiment={active} threshold={threshold} onThreshold={setThreshold} onReview={review} onRetry={retry} retryState={retryGraph} retryRunning={retryRunning} retryField={retryField} />}</main>}
      <main className="workspace-content" style={{ display: tab === 'segments' ? undefined : 'none' }}><SegmentationWorkspace source={source} sourceName={file?.name ?? sample ?? 'Page'} settings={settings} structured={structured} template={parsedTemplate} templateError={templateError} busy={busy} onOutput={setLineOutput} onShowOutput={() => setTab('output')} onBusy={value => { if (value) mark('lines'); setSegmentationBusy(value); }} /></main>
      {tab === 'output' && <main className="workspace-content">
        <LineOutput output={lineOutput} onRead={() => setTab('segments')} />
        <RunOutputs state={graph} experiment={active} blocks={blocks} running={running} onReview={() => setTab('review')} onHistory={() => setTab('results')} onUseOcr={useOcrBranches} />
      </main>}
      {tab === 'results' && <main className="workspace-content" data-demo="results"><ExperimentResults experiments={experiments} active={active} /></main>}
    </>}
    </div>
    {outputSettingsOpen && <OutputSettings enabled={structured} text={templateText} presets={outputPresets} busy={busy} initialFields={outputFieldDefinitions} onSave={(enabled, text, fields) => { setStructured(enabled); setTemplateText(text); setOutputFieldDefinitions(fields); }} onClose={() => { setOutputSettingsOpen(false); requestAnimationFrame(() => outputSettingsTrigger.current?.focus()); }} />}
    {demo && !outputSettingsOpen && blocks.length > 0 && <DemoGuide steps={demoSteps} tab={tab} onClose={() => setDemo(false)} />}
    <OutputPanel block={blocks.find(b => b.id === selectedBlock) ?? null} blocks={blocks} graphState={graph} onClose={() => setSelectedBlock(null)} />
  </div>;
}

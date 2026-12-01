import { useEffect, useRef, useState } from 'react';
import { fetchBlocks, fetchOutputOptions, fetchSamples, startRun, streamEvents, type BlockMeta, type RunEvent, type RunInput, type SampleMeta, type OutputConfig, type OutputPreset } from './api';
import { defaultEnabledBlocks, type GraphState } from './PipelineGraph';
import { OutputPanel } from './OutputPanel';
import { ExperimentResults } from './ExperimentResults';
import { OutputSettings } from './OutputSettings';
import { countTemplateFields, parseTemplate, type OutputField } from './outputFields';
import { LineOutput, type LineOutputSnapshot } from './LineOutput';
import { SetupView } from './views/SetupView';
import { ReadingsView } from './views/ReadingsView';
import { ConsensusView } from './views/ConsensusView';
import { AnalysisView } from './views/AnalysisView';
import { sourceEnabled, sourcesFrom } from './sources';
import { SegmentationWorkspace } from './SegmentationWorkspace';
import { DemoGuide, type DemoStep } from './DemoGuide';
import { CLEAN, agreementFrom, downloadJSON, isDegraded, transformImage, type Experiment, type Perturbation, type Region, type Review } from './experiments';

const EMPTY: GraphState = { status: {}, output: {}, error: {}, cached: {} };
type Tab = 'setup' | 'readings' | 'consensus' | 'analysis' | 'experiments' | 'lines';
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
  const [tab, setTab] = useState<Tab>('setup');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => window.innerWidth < 1000);
  const [outputSettingsOpen, setOutputSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<Perturbation>(CLEAN);
  const [source, setSource] = useState<string | null>(null);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [threshold, setThreshold] = useState(.8);
  const [focusField, setFocusField] = useState<string | null>(null);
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
  function stopWaiting() {
    stream.current?.close(); retryStream.current?.close();
    setRunning(false); setRetryRunning(false);
    setError('Stopped watching this run. Backend work may finish in the background; the interrupted run is excluded from experiment statistics.');
  }
  const fullRuns = experiments.filter(e => !e.retryOf);
  const demoSteps: DemoStep[] = [
    { id: 'page', tab: 'setup', target: 'page', title: 'Pick a page', done: demoMarks.has('page') || Boolean(file),
      doThis: 'Choose a sample page, or upload a photo of a prescription.',
      say: 'This is a photographed handwritten clinical record. The goal is to turn it into structured, checkable fields.' },
    { id: 'preset', tab: 'setup', target: 'presets', title: 'Choose reading paths', done: demoMarks.has('preset'),
      doThis: 'Click "All" in Reading paths. Point at the table: each path is recognizer → extractor → translator, weight 1.',
      say: 'Each path reads the page independently and gets one vote per field.' },
    { id: 'run', target: 'run', title: 'Run the pipeline', done: fullRuns.length > 0,
      doThis: running ? 'Running. Watch the execution graph light up.' : 'Click "Run pipeline". Keep cached replay on for a fast demo.',
      say: 'The image is conditioned, read by every path, translated, then weighed field by field.' },
    { id: 'readings', tab: 'readings', target: 'tab-readings', title: 'Compare the readers', done: demoMarks.has('tab-readings'),
      doThis: 'Open Readings. Show the Field × reader table, then "Per reader" for raw OCR and model output.',
      say: 'Nothing is merged yet: these are the raw outputs of every engine, side by side.' },
    { id: 'consensus', tab: 'consensus', target: 'tab-consensus', title: 'Show the weighing', done: demoMarks.has('tab-consensus'),
      doThis: 'Open Consensus. Walk through the method, then click a Conflict field and read its computation.',
      say: 'Every decision is reproducible: the votes, the entropy formula with real numbers, and an independent re-derivation.' },
    { id: 'review', tab: 'consensus', target: 'review', title: 'Record a human decision', done: experiments.some(e => e.reviewEvents.length > 0),
      doThis: 'Mark the proposed value Correct or Wrong, or save a correction.',
      say: 'Low-agreement fields go to a person. Labels become ground truth for measuring the policy.' },
    { id: 'analysis', tab: 'analysis', target: 'tab-analysis', title: 'Show the accuracy', done: demoMarks.has('tab-analysis'),
      doThis: 'Open Analysis. Show Fig. 3 for this page, then switch to "All demo pages" and read the five headline numbers.',
      say: 'Scored against hand-written answer keys: the consensus proposed 100 values and none were wrong; the best single reader made 4 errors.' },
    { id: 'stress', tab: 'setup', target: 'stress', title: 'Stress-test the photo', done: fullRuns.some(e => isDegraded(e.settings)),
      doThis: 'Back in Setup, choose "Phone photo" under Input condition, then Run pipeline again.',
      say: 'Real photos are blurry and shadowed. We degrade the image on purpose and measure what breaks.' },
    { id: 'results', tab: 'experiments', target: 'tab-experiments', title: 'Compare runs', done: demoMarks.has('tab-experiments'),
      doThis: 'Open Experiments to compare the clean and degraded runs.',
      say: 'This is how we measure the trade-off between automating fields and sending them to review.' },
  ];
  const completedSteps = Object.values((retryRunning ? retryGraph : graph)?.status ?? {}).filter(s => s === 'done').length;
  const sources = sourcesFrom(blocks);
  const activeSources = sources.filter(s => sourceEnabled(s, enabled));
  const sourceIds = new Set(sources.flatMap(s => s.blockIds));
  const doneSources = sources.filter(s => s.blockIds.every(id => graph.status[id] === 'done') && s.blockIds.some(id => sourceIds.has(id))).length;
  const startedSources = sources.filter(s => s.blockIds.some(id => graph.status[id])).length;
  const steps: { id: Tab; n: string; label: string; hint: string | null }[] = [
    { id: 'setup', n: '1', label: 'Setup', hint: `${activeSources.length} paths` },
    { id: 'readings', n: '2', label: 'Readings', hint: startedSources ? `${doneSources}/${startedSources} done` : null },
    { id: 'consensus', n: '3', label: 'Consensus', hint: agreement?.rows.length ? `${agreement.summary.conflict} conflict${agreement.summary.conflict === 1 ? '' : 's'}` : null },
    { id: 'analysis', n: '4', label: 'Analysis', hint: samples.find(x => x.name === sample)?.has_truth && !file ? 'answer key' : null },
    { id: 'experiments', n: '5', label: 'Experiments', hint: experiments.length ? `${experiments.length} run${experiments.length === 1 ? '' : 's'}` : null },
  ];
  const TITLES: Record<Tab, [string, string]> = {
    setup: ['Setup', 'Choose the page, the reading paths and the input condition.'],
    readings: ['Readings', 'What each engine read, before anything is merged.'],
    consensus: ['Consensus', 'How each field is weighed across readers, and why.'],
    analysis: ['Analysis', 'Readers compared with each other and with the answer key.'],
    experiments: ['Experiments', 'Runs in this session, for comparison and export.'],
    lines: ['Line reading', 'Alternative method: detect lines, verify them, then extract.'],
  };
  const next: Partial<Record<Tab, Tab>> = { setup: 'readings', readings: 'consensus', consensus: 'analysis', analysis: 'experiments' };
  const go = (t: Tab) => { mark(`tab-${t}`); setTab(t); setSelectedBlock(null); if (window.innerWidth < 760) setSidebarCollapsed(true); };
  const docName = file?.name ?? sample ?? 'No page selected';

  return <div className={`app-shell ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
    <aside className="app-sidebar" aria-label="Workspace">
      <div className="brand"><span className="brand-mark" aria-hidden>✳</span><div className="sidebar-label"><strong>Spec</strong><small>Clinical record extraction</small></div>
        <button className="icon-button" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setSidebarCollapsed(v => !v)}>{sidebarCollapsed ? '›' : '‹'}</button></div>
      <nav className="steps" aria-label="Method">
        <span className="nav-heading sidebar-label">Method</span>
        {steps.map(s => <button key={s.id} data-demo={`tab-${s.id}`} className={tab === s.id ? 'active' : ''} aria-current={tab === s.id ? 'page' : undefined} title={s.label} onClick={() => go(s.id)}>
          <span className="step-n">{s.n}</span><span className="sidebar-label">{s.label}</span>{s.hint && <small className="sidebar-label">{s.hint}</small>}</button>)}
        <span className="nav-heading sidebar-label">Alternative method</span>
        <button data-demo="tab-lines" className={tab === 'lines' ? 'active' : ''} title="Line reading" onClick={() => go('lines')}><span className="step-n">↳</span><span className="sidebar-label">Line reading</span></button>
      </nav>
      <div className="doc-card sidebar-label">
        <span className="nav-heading">Current page</span>
        {source && <img src={source} alt="" />}
        <b title={docName}>{docName}</b>
        <small>{isDegraded(settings) ? 'Degraded input' : 'Clean input'} · {structured ? `${countTemplateFields(parsedTemplate ?? {})} fields` : 'plain text'} · {useCache ? 'cached replay' : 'live'}</small>
      </div>
      <div className="sidebar-foot"><button className={`demo-toggle ${demo ? 'on' : ''}`} aria-pressed={demo} onClick={() => { setSidebarCollapsed(false); setDemo(v => !v); }}><span aria-hidden>▷</span><span className="sidebar-label">Guided demo{demo ? ' · on' : ''}</span></button>
        <p className="sidebar-label">Research prototype. Agreement is not a guarantee of correctness.</p></div>
    </aside>
    <div className="app-main">
      <header className="runbar">
        <div className="runbar-title"><h1>{TITLES[tab][0]}</h1><p>{TITLES[tab][1]}</p></div>
        <div className="runbar-actions">
          <span className={`run-state ${busy ? 'live' : ''}`}><span className="pulse" />{segmentationBusy ? 'Reading lines…' : busy ? `Running · ${completedSteps} steps done` : active ? `Last run ${active.seconds.toFixed(1)}s · ${active.id.slice(0, 8)}` : 'Ready'}</span>
          {(running || retryRunning) && <button onClick={stopWaiting}>Stop waiting</button>}
          {templateError && <button className="warn-button" onClick={() => setOutputSettingsOpen(true)} title={templateError}>Fix output schema</button>}
          {tab !== 'lines' && next[tab] && !busy && fullRuns.length > 0 && <button onClick={() => go(next[tab]!)}>Next: {TITLES[next[tab]!][0]} →</button>}
          {tab !== 'lines' && <button className="primary" data-demo="run" onClick={() => run()} disabled={busy || !source || !blocks.length || Boolean(templateError) || activeSources.length === 0}>{running ? 'Running…' : 'Run pipeline'}</button>}
        </div>
      </header>
      {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError(null)}>Dismiss</button></div>}
      {!blocks.length ? <main className="view"><div className="empty"><h2>{error ? 'Pipeline unavailable' : 'Connecting to the pipeline…'}</h2><p>Start the API on port 8000 and reload.</p><button onClick={() => window.location.reload()}>Reload</button></div></main> : <main className="workspace">
        {tab === 'setup' && <SetupView blocks={blocks} visibleBlocks={visibleBlocks} enabled={enabled} busy={busy} graph={graph}
          onToggle={toggle} onSetEnabled={(ids, on) => { mark('preset'); setBlocksEnabled(ids, on); }} onInspect={id => { mark('inspect'); setSelectedBlock(id); }}
          samples={samples} sample={sample} file={file} source={source}
          onSample={name => { mark('page'); setSample(name || null); }} onFile={f => { if (f) mark('page'); setFile(f); }}
          useCache={useCache} onUseCache={setUseCache} settings={settings} onSettings={setSettings}
          structured={structured} fieldCount={countTemplateFields(parsedTemplate ?? {})} templateError={templateError} onEditSchema={() => setOutputSettingsOpen(true)} />}
        {tab === 'readings' && <ReadingsView blocks={blocks} graph={graph} enabled={enabled} running={running} onInspect={setSelectedBlock}
          onConsensus={field => { setFocusField(field ?? null); go('consensus'); }} onSetup={() => go('setup')}
          onDownload={active ? () => downloadJSON(`run-${active.id}.json`, active) : undefined} />}
        {tab === 'consensus' && (active?.outputConfig?.structured === false
          ? <div className="view"><div className="empty"><h2>This run produced plain text</h2><p>Consensus compares structured fields. Switch the output schema back to JSON in Setup.</p><button onClick={() => go('setup')}>Go to Setup</button></div></div>
          : <ConsensusView blocks={blocks} graph={graph} experiment={active} threshold={threshold} onThreshold={setThreshold} onReview={review} onRetry={retry}
              retryState={retryGraph} retryRunning={retryRunning} retryField={retryField} focus={focusField} onSetup={() => go('setup')} />)}
        {tab === 'analysis' && <AnalysisView blocks={blocks} graph={graph} sample={sample} uploaded={Boolean(file)} running={running} threshold={threshold} onSetup={() => go('setup')} />}
        {tab === 'experiments' && <div className="view" data-demo="results"><ExperimentResults experiments={experiments} active={active} /></div>}
        <div className="view" style={{ display: tab === 'lines' ? undefined : 'none' }}>
          <SegmentationWorkspace source={source} sourceName={docName} settings={settings} structured={structured} template={parsedTemplate} templateError={templateError} busy={busy}
            onOutput={setLineOutput} onShowOutput={() => document.getElementById('line-output')?.scrollIntoView({ behavior: 'smooth' })} onBusy={value => { if (value) mark('lines'); setSegmentationBusy(value); }} />
          <div id="line-output"><LineOutput output={lineOutput} onRead={() => window.scrollTo({ top: 0, behavior: 'smooth' })} /></div>
        </div>
      </main>}
    </div>
    {outputSettingsOpen && <OutputSettings enabled={structured} text={templateText} presets={outputPresets} busy={busy} initialFields={outputFieldDefinitions} onSave={(enabled, text, fields) => { setStructured(enabled); setTemplateText(text); setOutputFieldDefinitions(fields); }} onClose={() => setOutputSettingsOpen(false)} />}
    {demo && !outputSettingsOpen && blocks.length > 0 && <DemoGuide steps={demoSteps} tab={tab} onClose={() => setDemo(false)} />}
    <OutputPanel block={blocks.find(b => b.id === selectedBlock) ?? null} blocks={blocks} graphState={graph} onClose={() => setSelectedBlock(null)} />
  </div>;
}

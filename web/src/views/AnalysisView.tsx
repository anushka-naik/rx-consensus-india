import { useEffect, useMemo, useState } from 'react';
import { fetchAnalysis, fetchBenchmark, type Benchmark, type BlockMeta, type Evaluation, type LevelScore, type Pairwise, type RecordScore, type RunAnalysis } from '../api';
import type { GraphState } from '../PipelineGraph';
import { agreementFrom, downloadJSON } from '../experiments';
import { BarChart, CoverageCurve, Heatmap, type Bar } from '../charts';
import { LEVEL_LABEL, curvePoints, fieldTitle } from '../consensus';
import { sourcesFrom } from '../sources';
import { HindiBenchmarkPanel } from './HindiBenchmarkPanel';

interface Props {
  blocks: BlockMeta[]; graph: GraphState; sample: string | null; uploaded: boolean; running: boolean;
  threshold: number; onSetup: () => void;
}
type Scope = 'run' | 'corpus' | 'hindi';

export function AnalysisView(p: Props) {
  const [scope, setScope] = useState<Scope>('run');
  const sources = sourcesFrom(p.blocks);
  const label = (id: string) => id === 'consensus' ? 'Consensus' : sources.find(s => s.id === id)?.label ?? id;
  return <div className="view analysis-view">
    <div className="view-bar">
      <p className="lede">{scope === 'run'
        ? 'How the readers of this page compare with each other and, where an answer key exists, with the truth.'
        : scope === 'corpus'
          ? 'Every demo page with a hand-written answer key, scored from saved readings with the same code as a live run.'
          : 'External benchmark on public, human-labelled data: the Devanagari readers on real handwritten Hindi words.'}</p>
      <div className="seg"><button className={scope === 'run' ? 'on' : ''} onClick={() => setScope('run')}>This run</button>
        <button className={scope === 'corpus' ? 'on' : ''} onClick={() => setScope('corpus')}>All demo pages</button>
        <button className={scope === 'hindi' ? 'on' : ''} onClick={() => setScope('hindi')}>Hindi handwriting (public data)</button></div>
    </div>
    {scope === 'run' ? <RunAnalysisPanel {...p} label={label} />
      : scope === 'corpus' ? <CorpusPanel label={label} threshold={p.threshold} />
      : <HindiBenchmarkPanel threshold={p.threshold} />}
  </div>;
}

// ---------------------------------------------------------------------------

function RunAnalysisPanel({ graph, blocks, sample, uploaded, running, threshold, onSetup, label }: Props & { label: (id: string) => string }) {
  const agreement = agreementFrom(graph);
  const [analysis, setAnalysis] = useState<RunAnalysis | null>(null);
  const [error, setError] = useState('');
  const records = useMemo(() => {
    const out: Record<string, unknown> = {};
    for (const s of sourcesFrom(blocks)) {
      if (!agreement?.sources.includes(s.id) || !s.translateId) continue;
      out[s.id] = (graph.output[s.translateId] as { fields?: unknown } | undefined)?.fields ?? null;
    }
    return out;
  }, [agreement, blocks, graph.output]);
  useEffect(() => {
    if (!agreement?.rows.length || running) return;
    let live = true;
    fetchAnalysis(records, agreement.rows, uploaded ? null : sample).then(a => live && setAnalysis(a)).catch(e => live && setError(String(e)));
    return () => { live = false; };
  }, [agreement, records, sample, uploaded, running]);

  if (!agreement?.rows.length) return <div className="empty"><h2>Run the pipeline first</h2><p>Analysis compares at least two reading paths on one page.</p><button onClick={onSetup}>Go to Setup</button></div>;
  if (error) return <p className="bad-text">{error}</p>;
  if (!analysis) return <p className="muted">Analysing…</p>;
  const ev = analysis.evaluation;
  const inConsensus = agreement.sources.map(src => {
    const voted = agreement.rows.filter(r => r.values[src] != null);
    return { src, voted: voted.length, with: voted.filter(r => r.in_consensus[src]).length };
  });

  return <>
    {ev ? <Headline ev={ev} label={label} /> : <section className="panel notice"><b>No answer key for this page.</b> Agreement statistics below describe how the readers relate to each other; they say nothing about correctness. Choose a page marked “answer key” in Setup to score accuracy.</section>}

    <div className="analysis-grid">
      {ev && <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 3</span><h2>Accuracy against the answer key</h2></header>
        <BarChart caption="Accuracy per reader and for the consensus" bars={accuracyBars(ev.readers, ev.consensus, label)} />
        <p className="caveat">Share of answer-key items each reader got right; hover for correct / wrong / missed / invented. The consensus is the record the vote proposes (majority fields only).</p>
      </section>}

      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. {ev ? 4 : 3}</span><h2>Agreement between readers</h2></header>
        <PairwiseMatrix pairwise={analysis.pairwise} label={label} />
        <p className="caveat">Positive agreement: of the fields at least one of the two readers filled, the share where both gave the same value. High agreement between two readers that share an extractor is expected and is not independent evidence.</p>
      </section>

      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. {ev ? 5 : 4}</span><h2>How often each reader sides with the majority</h2></header>
        <BarChart bars={inConsensus.map(r => ({ key: r.src, label: label(r.src), sub: `${r.voted} fields read`, value: r.voted ? r.with / r.voted : null,
          detail: <><b>{label(r.src)}</b><br />{r.with} of {r.voted} values it gave matched the consensus</> }))} />
        <p className="caveat">Computed from the vote alone, without the answer key: a reader far below the others is usually reading the page badly.</p>
      </section>

      {ev && <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 6</span><h2>Does agreement predict correctness?</h2></header>
        <LevelBars byLevel={ev.by_level} />
        <CoverageCurve points={curvePoints(ev.rows.map(r => ({ score: 1 - r.entropy, correct: r.correct })))} tau={threshold} />
      </section>}
    </div>

    {ev && (() => { const b = Object.entries(ev.readers).sort((x, y) => (y[1].accuracy ?? 0) - (x[1].accuracy ?? 0))[0];
      return <RuleTable strict={ev.consensus} lenient={ev.present_consensus} best={b[1]} bestLabel={label(b[0])} />; })()}
    {ev && <TruthTable ev={ev} label={label} />}
    {ev && <button className="export" onClick={() => downloadJSON(`analysis-${sample}.json`, analysis)}>Export analysis (JSON)</button>}
  </>;
}

function Headline({ ev, label }: { ev: Evaluation; label: (id: string) => string }) {
  const best = Object.entries(ev.readers).sort((a, b) => (b[1].accuracy ?? 0) - (a[1].accuracy ?? 0))[0];
  const c = ev.consensus;
  const decided = c.correct + c.wrong;
  return <section className="stats">
    <div className="stat"><b>{c.total}</b><span>answer-key items</span></div>
    <div className="stat agree"><b>{pct(c.accuracy)}</b><span>consensus accuracy</span><small>{c.correct}/{c.total} correct</small></div>
    <div className="stat"><b>{decided ? pct(c.correct / decided) : '—'}</b><span>consensus precision</span><small>{c.wrong} wrong of {decided} proposed</small></div>
    <div className="stat"><b>{pct(best?.[1].accuracy)}</b><span>best single reader</span><small>{best && label(best[0])}</small></div>
    <div className="stat"><b>{c.extra}</b><span>invented items in consensus</span></div>
  </section>;
}

// ---------------------------------------------------------------------------

// Recomputed on every page load, kept for this session: it reads only cached readings.
let benchmarkMemo: Benchmark | null = null;

function CorpusPanel({ label, threshold }: { label: (id: string) => string; threshold: number }) {
  const [bench, setBench] = useState<Benchmark | null>(benchmarkMemo);
  const [error, setError] = useState('');
  useEffect(() => {
    if (benchmarkMemo) return;
    fetchBenchmark().then(b => { benchmarkMemo = b; setBench(b); }).catch(e => setError(String(e)));
  }, []);
  if (error) return <p className="bad-text">{error}</p>;
  if (!bench) return <p className="muted">Scoring every demo page against its answer key (a few seconds)…</p>;
  if (!bench.samples.length) return <div className="empty"><h2>No scored pages yet</h2><p>Pages with an answer key need their readings cached first (run each once, or scripts/prewarm_demo_cache.py).</p></div>;
  const c = bench.consensus;
  const decided = c.correct + c.wrong;
  const readers = Object.entries(bench.readers);
  const best = [...readers].sort((a, b) => (b[1].accuracy ?? 0) - (a[1].accuracy ?? 0))[0];
  const items = bench.samples.reduce((n, s) => n + s.consensus.total, 0);
  return <>
    <section className="stats">
      <div className="stat"><b>{bench.samples.length}</b><span>pages scored</span><small>{items} answer-key items</small></div>
      <div className="stat agree"><b>{pct(c.accuracy)}</b><span>consensus accuracy</span><small>{c.correct}/{c.total}</small></div>
      <div className="stat"><b>{decided ? pct(c.correct / decided) : '—'}</b><span>consensus precision</span><small>{c.wrong} wrong of {decided} proposed</small></div>
      <div className="stat"><b>{pct(best?.[1].accuracy)}</b><span>best single reader</span><small>{best && label(best[0])}</small></div>
      <div className="stat"><b>{c.extra}</b><span>invented items in consensus</span><small>vs {Math.max(...readers.map(r => r[1].extra))} for the worst reader</small></div>
    </section>
    {Object.keys(bench.incomplete).length > 0 && <p className="caveat">Not yet scored (readings not cached): {Object.keys(bench.incomplete).join(', ')}.</p>}

    <div className="analysis-grid">
      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 7</span><h2>Accuracy over all scored pages</h2></header>
        <BarChart bars={accuracyBars(bench.readers as Record<string, RecordScore>, c as RecordScore, label)} />
        <p className="caveat">Micro-averaged over every answer-key item. Hover for counts.</p>
      </section>
      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 8</span><h2>Agreement between readers, all pages</h2></header>
        <PairwiseMatrix pairwise={bench.pairwise} label={label} />
      </section>
      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 9</span><h2>Does agreement predict correctness?</h2></header>
        <LevelBars byLevel={bench.by_level} />
        <CoverageCurve points={curvePoints(bench.rows)} tau={threshold} />
      </section>
      <section className="panel flush wide">
        <header className="panel-head"><span className="step-tag">Table 4</span><h2>Accuracy by page</h2></header>
        <div className="table-scroll"><table className="data-table compact heat-table">
          <thead><tr><th>Page</th>{readers.map(([id]) => <th key={id} className="num">{label(id)}</th>)}<th className="num">Consensus</th></tr></thead>
          <tbody>{bench.samples.map(s => <tr key={s.name}><td><b>{s.name.replace(/\.(png|jpe?g)$/i, '')}</b><small>{s.scenario}</small></td>
            {readers.map(([id]) => <HeatCell key={id} v={s.readers[id]?.accuracy} detail={`${s.readers[id]?.correct}/${s.readers[id]?.total}`} />)}
            <HeatCell v={s.consensus.accuracy} detail={`${s.consensus.correct}/${s.consensus.total}`} strong /></tr>)}</tbody>
        </table></div>
      </section>
    </div>
    {best && <RuleTable strict={c} lenient={bench.present_consensus} best={best[1]} bestLabel={label(best[0])} />}
    <section className="panel method-note">
      <h3>How these numbers are produced</h3>
      <p>Each answer-key item (name, age, each condition, each medicine's name, dose and frequency, each vital, each allergy) is <b>correct</b>, <b>wrong</b> or <b>missed</b>; items a reader lists that are not on the page count as <b>invented</b>. Values match by the same rules as the vote (numbers and units must agree; frequencies compare as doses per day; drugs by lexicon identity). Two leniencies: a dose counts as correct if it gives either the strength or the quantity the key lists for that drug, and names allow honorifics and transliteration (fuzzy ≥ 85). Answer keys: <code>samples/demo/*.truth.json</code>; code: <code>src/pipeline/evaluation.py</code>.</p>
      <p className="caveat">{bench.samples.length} synthetic pages is a demonstration, not a benchmark: confidence intervals at this size are wide, and the pages were generated for this demo. Report these as a feasibility result.</p>
      <button onClick={() => downloadJSON('benchmark.json', bench)}>Export benchmark (JSON)</button>
    </section>
  </>;
}

// ---------------------------------------------------------------------------

const pct = (v: number | null | undefined) => v == null ? '—' : `${Math.round(v * 100)}%`;

function accuracyBars(readers: Record<string, RecordScore>, consensus: RecordScore, label: (id: string) => string): Bar[] {
  const bar = (id: string, s: RecordScore, strong = false): Bar => ({
    key: id, label: label(id), strong, value: s.accuracy, sub: `${s.correct}/${s.total}`,
    detail: <><b>{label(id)}</b><br />{s.correct} correct · {s.wrong} wrong · {s.missed} missed<br />{s.extra} invented item{s.extra === 1 ? '' : 's'}</>,
  });
  return [bar('consensus', consensus, true), ...Object.entries(readers).sort((a, b) => (b[1].accuracy ?? 0) - (a[1].accuracy ?? 0)).map(([id, s]) => bar(id, s))];
}

function PairwiseMatrix({ pairwise, label }: { pairwise: Pairwise; label: (id: string) => string }) {
  const find = (a: string, b: string) => pairwise.pairs.find(p => (p.a === a && p.b === b) || (p.a === b && p.b === a));
  return <Heatmap sources={pairwise.sources} label={label} rate={(a, b) => find(a, b)?.rate ?? null}
    detail={(a, b) => { const p = find(a, b); return <><b>{label(a)} × {label(b)}</b><br />{p ? `${p.agree} of ${p.compared} fields agree` : 'never compared'}</>; }} />;
}

function LevelBars({ byLevel }: { byLevel: Record<string, LevelScore> }) {
  const levels = (['agree', 'majority'] as const).map(l => ({ l, ...byLevel[l] }));
  const conflicts = byLevel.conflict;
  return <div className="levels">
    <BarChart bars={levels.map(v => ({ key: v.l, label: LEVEL_LABEL[v.l], sub: `${v.fields} fields`, value: v.decided ? v.correct / v.decided : null,
      detail: <><b>{LEVEL_LABEL[v.l]}</b><br />{v.correct} of {v.decided} proposed values correct</> }))} />
    <p className="caveat">Accuracy of the value the vote proposed, by agreement level. {conflicts.fields} conflicting field{conflicts.fields === 1 ? '' : 's'} proposed no value and went to review. Below: share of fields auto-accepted, and how many of those are right, as the threshold rises.</p>
  </div>;
}

type Score = { correct: number; total: number; wrong: number; extra: number; missed: number };
function RuleTable({ strict, lenient, best, bestLabel }: { strict: Score; lenient: Score; best: Score; bestLabel: string }) {
  const row = (name: string, note: string, s: Score, chosen = false) => <tr className={chosen ? 'win' : ''}>
    <td><b>{name}</b>{chosen && <span className="tag good">used</span>}<small>{note}</small></td>
    <td className="num">{pct(s.total ? s.correct / s.total : null)}</td>
    <td className="num">{pct(s.correct + s.wrong ? s.correct / (s.correct + s.wrong) : null)}</td>
    <td className="num">{s.wrong}</td><td className="num">{s.missed}</td><td className="num">{s.extra}</td></tr>;
  return <section className="panel flush">
    <header className="panel-head"><span className="step-tag">Table 6</span><h2>Voting rule comparison (ablation)</h2></header>
    <div className="table-scroll"><table className="data-table compact">
      <thead><tr><th>Rule</th><th className="num">Accuracy</th><th className="num">Precision</th><th className="num">Wrong</th><th className="num">No value</th><th className="num">Invented</th></tr></thead>
      <tbody>
        {row('Strict majority', 'A value needs more than half of all readers; “found nothing” counts as a vote.', strict, true)}
        {row('Present-only majority', 'More than half of the readers that answered, and at least two of them.', lenient)}
        {row(`Best single reader (${bestLabel})`, 'Chosen after seeing the answer key, so an optimistic upper reference.', best)}
      </tbody>
    </table></div>
    <p className="foot">Precision = correct ÷ values proposed. The strict rule abstains more and invents less; for clinical data an unfilled field is safer than an invented one, so it is the decision rule.</p>
  </section>;
}

function HeatCell({ v, detail, strong }: { v: number | null | undefined; detail: string; strong?: boolean }) {
  return <td className={`num heat ${strong ? 'strong' : ''} ${v != null && v > .55 ? 'dark' : ''}`} title={detail}
    style={{ background: v == null ? undefined : `color-mix(in oklab, var(--accent) ${Math.round(6 + v * 80)}%, white)` }}>{pct(v)}</td>;
}

function TruthTable({ ev, label }: { ev: Evaluation; label: (id: string) => string }) {
  const readers = Object.keys(ev.readers);
  const mark = (s: string | undefined) => s === 'correct' ? <span className="tick good">✓</span> : s === 'wrong' ? <span className="tick bad">✗</span> : <span className="tick muted">–</span>;
  const status = (score: RecordScore, field: string) => score.items.find(i => i.field === field)?.status;
  const extras = [...Object.entries(ev.readers).flatMap(([id, s]) => s.extras.map(e => ({ id, ...e })))];
  return <section className="panel flush">
    <header className="panel-head"><span className="step-tag">Table 5</span><h2>Field by field against the answer key</h2>
      <span className="muted small">✓ correct · ✗ wrong · – missed</span></header>
    <div className="table-scroll"><table className="data-table compact truth-table">
      <thead><tr><th>Field</th><th>Answer key</th>{readers.map(r => <th key={r} className="num">{label(r)}</th>)}<th className="num">Consensus</th><th>Consensus value</th></tr></thead>
      <tbody>{ev.consensus.items.map(item => <tr key={item.field}>
        <td>{fieldTitle(item.field)}</td><td>{String(item.truth)}</td>
        {readers.map(r => <td key={r} className="num">{mark(status(ev.readers[r], item.field))}</td>)}
        <td className="num">{mark(item.status)}</td>
        <td className="muted">{item.predicted == null ? '' : Array.isArray(item.predicted) ? item.predicted.join(', ') : String(item.predicted)}</td>
      </tr>)}</tbody>
    </table></div>
    {extras.length > 0 && <p className="foot"><b>Invented by a reader (not on the page):</b> {extras.map((e, i) => <span key={i}>{label(e.id)}: “{e.predicted}”</span>)}</p>}
  </section>;
}

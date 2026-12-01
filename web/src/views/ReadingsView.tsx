import { useState } from 'react';
import type { BlockMeta, InferenceAttempt, TranslateOutput } from '../api';
import type { GraphState } from '../PipelineGraph';
import { agreementFrom } from '../experiments';
import { FailureNotice, InferenceNotice } from '../InferenceNotice';
import { LEVEL_LABEL, fieldName, flattenFields } from '../consensus';
import { sourceEnabled, sourcesFrom, type Source } from '../sources';

interface Props {
  blocks: BlockMeta[]; graph: GraphState; enabled: Set<string>; running: boolean;
  onInspect: (id: string) => void; onConsensus: (field?: string) => void; onSetup: () => void;
  onDownload?: () => void;
}
type Mode = 'matrix' | 'readers';

export function ReadingsView({ blocks, graph, enabled, running, onInspect, onConsensus, onSetup, onDownload }: Props) {
  const agreement = agreementFrom(graph);
  const [mode, setMode] = useState<Mode>('matrix');
  const sources = sourcesFrom(blocks).filter(s => sourceEnabled(s, enabled) || s.blockIds.some(id => graph.status[id]));
  const started = sources.some(s => s.blockIds.some(id => graph.status[id]));
  const effective: Mode = agreement?.rows.length ? mode : 'readers';

  if (!started) return <div className="view"><div className="empty">
    <h2>No readings yet</h2><p>Choose a page and reading paths in Setup, then press <b>Run pipeline</b>. Each path's output appears here as it finishes.</p>
    <button onClick={onSetup}>Go to Setup</button></div></div>;

  return <div className="view">
    <div className="view-bar">
      <p className="lede">{sources.length} reading paths. {running ? 'Results stream in as each step finishes.' : 'Every value below is a raw model output — nothing has been merged yet.'}</p>
      {onDownload && !running && <button onClick={onDownload}>Download this run</button>}
      <div className="seg">
        <button className={effective === 'matrix' ? 'on' : ''} disabled={!agreement?.rows.length} onClick={() => setMode('matrix')}>Field × reader</button>
        <button className={effective === 'readers' ? 'on' : ''} onClick={() => setMode('readers')}>Per reader</button>
      </div>
    </div>
    {effective === 'matrix' && agreement ? <Matrix agreement={agreement} sources={sources} onConsensus={onConsensus} />
      : <div className="reader-grid">{sources.map(s => <ReaderCard key={s.id} source={s} graph={graph} onInspect={onInspect} />)}</div>}
  </div>;
}

function Matrix({ agreement, sources, onConsensus }: { agreement: NonNullable<ReturnType<typeof agreementFrom>>; sources: Source[]; onConsensus: (f?: string) => void }) {
  const cols = agreement.sources;
  const label = (id: string) => sources.find(s => s.id === id)?.label ?? id;
  return <section className="panel flush">
    <header className="panel-head"><span className="step-tag">Table 1</span><h2>Extracted value by field and reader</h2>
      <span className="muted small">After translation to English. Click a row to see how it was weighed.</span></header>
    <div className="table-scroll"><table className="data-table matrix">
      <thead><tr><th>Field</th>{cols.map(c => <th key={c}>{label(c)}<small>{sources.find(s => s.id === c)?.extractor}</small></th>)}<th>Consensus</th><th className="num">s / n</th></tr></thead>
      <tbody>{agreement.rows.map((row, i) => {
        const name = fieldName(row.field);
        const section = i === 0 || fieldName(agreement.rows[i - 1].field).section !== name.section ? name.section : null;
        return [section && <tr key={`s-${row.field}`} className="section-row"><td colSpan={cols.length + 3}>{section}</td></tr>,
          <tr key={row.field} className="click" onClick={() => onConsensus(row.field)}>
            <td className={name.indent ? 'indent' : ''}>{name.label}</td>
            {cols.map(c => {
              // Dose/frequency are only voted on by paths that found the drug.
              if (!(c in row.values)) return <td key={c} className="cell-novote" title="Did not find this medicine, so it does not vote on its dose or frequency">n/a</td>;
              const v = row.values[c];
              const cls = v === null ? 'cell-absent' : row.in_consensus[c] ? 'cell-agree' : 'cell-dissent';
              return <td key={c} className={cls}>{v ?? '—'}</td>;
            })}
            <td><span className={`level ${row.level}`}>{LEVEL_LABEL[row.level]}</span> {row.consensus ?? <span className="muted">none</span>}</td>
            <td className="num">{row.support}/{row.n}</td>
          </tr>];
      })}</tbody>
    </table></div>
    <p className="foot"><span className="key cell-agree">in consensus</span><span className="key cell-dissent">dissenting</span><span className="key cell-absent">— not found (votes ∅)</span><span className="key cell-novote">n/a = not voting</span>
      {Object.keys(agreement.excluded).length > 0 && <> · Excluded: {Object.entries(agreement.excluded).map(([id, why]) => `${label(id)} (${why})`).join('; ')}</>}</p>
  </section>;
}

type Tab = 'ocr' | 'extracted' | 'translated' | 'lexicon';

function ReaderCard({ source, graph, onInspect }: { source: Source; graph: GraphState; onInspect: (id: string) => void }) {
  const ocr = source.ocrId ? graph.output[source.ocrId] as { text?: string } | undefined : undefined;
  const extracted = graph.output[source.id] as { fields?: unknown; text?: string; error?: string; inference?: InferenceAttempt[] } | undefined;
  const translated = source.translateId ? graph.output[source.translateId] as TranslateOutput | undefined : undefined;
  const tabs: { id: Tab; label: string; ready: boolean }[] = [
    ...(source.ocrId ? [{ id: 'ocr' as Tab, label: 'OCR text', ready: Boolean(ocr) }] : []),
    { id: 'extracted', label: 'Extracted', ready: Boolean(extracted) },
    { id: 'translated', label: 'English', ready: Boolean(translated) },
    { id: 'lexicon', label: `Drug lexicon${translated?.lexicon?.length ? ` · ${translated.lexicon.length}` : ''}`, ready: Boolean(translated?.lexicon?.length) },
  ];
  const [chosen, setTab] = useState<Tab | null>(null);
  // Until the user picks a tab, show the most processed output available.
  const ready = (id: Tab) => tabs.some(t => t.id === id && t.ready);
  const tab: Tab = chosen && ready(chosen) ? chosen : (['translated', 'extracted', 'ocr'] as Tab[]).find(ready) ?? tabs[0].id;
  const failed = source.blockIds.find(id => graph.error[id]);
  const running = source.blockIds.find(id => graph.status[id] === 'running');
  const allCached = source.blockIds.every(id => graph.cached[id]);
  const done = source.blockIds.every(id => graph.status[id] === 'done');

  return <article className="panel reader-card">
    <header className="reader-head">
      <div><h3>{source.label}</h3><p className="chain">{[source.recognizer.startsWith('None') ? 'image' : source.recognizer, source.extractor, source.translator].join(' → ')}</p></div>
      <span className={`tag ${failed ? 'bad' : running ? 'live' : done ? 'good' : ''}`}>{failed ? 'Failed' : running ? 'Running' : done ? (allCached ? 'Cached' : 'Done') : 'Waiting'}</span>
    </header>
    <nav className="tabs">{tabs.map(t => <button key={t.id} className={tab === t.id ? 'on' : ''} disabled={!t.ready} onClick={() => setTab(t.id)}>{t.label}</button>)}</nav>
    <div className="reader-body">
      {failed ? <FailureNotice message={graph.error[failed]} details={graph.failureDetails?.[failed]} />
        : running && !tabs.find(t => t.id === tab)?.ready ? <p className="muted small">{graph.detail?.[running] ?? 'Working…'}</p>
        : tab === 'ocr' ? <pre className="mono-block">{ocr?.text || 'No text detected.'}</pre>
        : tab === 'extracted' ? (typeof extracted?.text === 'string' ? <pre className="mono-block">{extracted.text}</pre> : <FieldList value={extracted?.fields} />)
        : tab === 'translated' ? <FieldList value={translated?.fields} original={translated?.original_fields} />
        : <table className="data-table compact"><thead><tr><th>Read as</th><th>Lexicon match</th><th className="num">Score</th><th>Effect</th></tr></thead>
            <tbody>{translated?.lexicon?.map((m, i) => <tr key={i}><td>{m.read_as}</td><td>{m.matched ?? <span className="bad-text">no match</span>}</td><td className="num">{m.score ?? '—'}</td>
              <td>{!m.matched ? <span className="tag bad">Unknown drug</span> : m.applied === false ? <span className="tag warn" title="Too weak to overwrite what was read; look-alike drug names sit in this range">Suggestion only</span> : <span className="tag good">Name normalized</span>}</td></tr>)}</tbody></table>}
      {!failed && <InferenceNotice attempts={extracted?.inference} />}
    </div>
    <footer className="reader-foot">{source.blockIds.map(id => <button key={id} className="link" onClick={() => onInspect(id)}>{id}</button>)}</footer>
  </article>;
}

function FieldList({ value, original }: { value: unknown; original?: unknown }) {
  const rows = flattenFields(value);
  const orig = new Map(flattenFields(original).map(r => [r.path, r.value]));
  if (!rows.length) return <p className="muted small">No fields.</p>;
  if (rows.every(r => r.value === null)) return <p className="muted small">The extractor returned an empty template — it found nothing it could read.</p>;
  return <table className="data-table compact fields"><tbody>{rows.map(r => {
    const o = orig.get(r.path);
    return <tr key={r.path}><th>{r.path}</th><td>{r.value ?? <span className="muted">—</span>}{o && o !== r.value && <small className="orig">{o}</small>}</td></tr>;
  })}</tbody></table>;
}

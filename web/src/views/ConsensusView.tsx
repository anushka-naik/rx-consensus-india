import { useMemo, useRef, useState, type PointerEvent } from 'react';
import type { AgreementOutput, AgreementRow, BlockMeta } from '../api';
import type { GraphState } from '../PipelineGraph';
import { accepts, agreementFrom, candidate, cropImage, downloadJSON, evidenceBoxes, matchesEvidence, type Experiment, type Region, type Review } from '../experiments';
import { FUZZY_THRESHOLD, LEVEL_LABEL, derive, entropyTerms, fieldName, fieldTitle, verified, voteOf, type Derivation, type Vote } from '../consensus';
import { sourcesFrom } from '../sources';

interface Props {
  blocks: BlockMeta[]; graph: GraphState; experiment: Experiment | undefined;
  threshold: number; onThreshold: (n: number) => void;
  onReview: (field: string, review: Review) => void; onRetry: (blob: Blob, field: string, region: Region) => void;
  retryState: GraphState | null; retryRunning: boolean; retryField: string | null;
  focus: string | null; onSetup: () => void;
}

export function ConsensusView(p: Props) {
  const agreement = agreementFrom(p.graph);
  const sources = sourcesFrom(p.blocks);
  const label = (id: string) => sources.find(s => s.id === id)?.label ?? id;
  const [cause, setCause] = useState<string | null>(null);
  const [showNoise, setShowNoise] = useState(false);
  const [selected, setSelected] = useState<string | null>(p.focus);
  // A field chosen in Readings takes over the selection when it changes.
  const [lastFocus, setLastFocus] = useState(p.focus);
  if (p.focus !== lastFocus) { setLastFocus(p.focus); if (p.focus) setSelected(p.focus); }

  const derivations = useMemo(() => new Map((agreement?.rows ?? []).map(r => [r.field, derive(r)])), [agreement]);
  const rows = agreement?.rows ?? [];
  if (!agreement || !rows.length) return <div className="view"><div className="empty">
    <h2>Nothing to weigh yet</h2>
    <p>{agreement?.note ?? 'Consensus compares the fields extracted by two or more reading paths. Select at least two paths in Setup and run the pipeline.'}</p>
    <button onClick={p.onSetup}>Go to Setup</button></div></div>;

  // Items only one reader listed at all (e.g. OCR junk read as a medicine):
  // they never reach a consensus, so folding them away changes no decision.
  const noise = rows.filter(singleReader);
  const shown = rows.filter(r => (showNoise || !singleReader(r) || r.field === selected) && (!cause || (r.level !== 'agree' && r.diagnosis?.cause === cause)));
  const row = rows.find(r => r.field === selected) ?? shown[0] ?? rows[0];
  const accepted = rows.filter(r => accepts(r, p.threshold));
  const allVerified = [...derivations.values()].every(verified);
  const s = agreement.summary;
  const causes = Object.entries(agreement.diagnosis_summary ?? {});

  return <div className="view consensus-view">
    <Method sources={agreement.sources.map(id => sources.find(s => s.id === id) ?? { id, label: id, recognizer: '?', extractor: '?', translator: '?' })} excluded={agreement.excluded} label={label} threshold={p.threshold} />

    <section className="stats">
      <Stat k={rows.length} label="fields compared" />
      <Stat k={s.agree} label="unanimous" cls="agree" />
      <Stat k={s.majority} label="majority" cls="majority" />
      <Stat k={s.conflict} label="conflict" cls="conflict" sub={noise.length ? `${noise.length} listed by one reader only` : undefined} />
      <Stat k={s.agreement_rate === null ? '—' : `${Math.round(s.agreement_rate * 100)}%`} label="unanimity rate" sub={agreement.before_translation?.agreement_rate != null ? `${Math.round(agreement.before_translation.agreement_rate * 100)}% before translation` : undefined} />
      <Stat k={`${accepted.length}/${rows.length}`} label={`auto-accepted at τ = ${p.threshold.toFixed(2)}`} />
      <Stat k={allVerified ? '✓' : '!'} label={allVerified ? 'all scores re-derived' : 'some scores differ'} cls={allVerified ? 'agree' : 'conflict'} />
    </section>

    <SafetyPanel agreement={agreement} label={label} onSelect={setSelected} />

    <div className="consensus-grid">
      <section className="panel flush field-index">
        <header className="panel-head"><span className="step-tag">Table 2</span><h2>Fields</h2></header>
        <label className="slider tau"><span>Acceptance threshold τ<output>{p.threshold.toFixed(2)}</output></span>
          <input type="range" min="0" max="1" step="0.05" value={p.threshold} onChange={e => p.onThreshold(Number(e.target.value))} /></label>
        {causes.length > 0 && <div className="chips">
          <button className={!cause ? 'on' : ''} onClick={() => setCause(null)}>All</button>
          {causes.map(([c, n]) => <button key={c} className={cause === c ? 'on' : ''} title={rows.find(r => r.diagnosis?.cause === c)?.diagnosis?.explanation}
            onClick={() => setCause(c)}>{rows.find(r => r.diagnosis?.cause === c)?.diagnosis?.label ?? c} · {n}</button>)}
        </div>}
        <div className="table-scroll"><table className="data-table field-table">
          <thead><tr><th>Field</th><th className="num">s/n</th><th className="num">H</th><th>Decision</th></tr></thead>
          <tbody>{shown.map(r => {
            const name = fieldName(r.field); const reviewed = p.experiment?.reviews[r.field];
            return <tr key={r.field} className={`click ${row.field === r.field ? 'selected' : ''}`} onClick={() => setSelected(r.field)}>
              <td><div className="fname"><span className={`dot ${r.level}`} /><span>{name.section !== name.label && <small>{name.indent ? `${name.section} · ${name.item}` : name.section}</small>}{name.label}</span></div></td>
              <td className="num">{r.support}/{r.n}</td><td className="num">{r.entropy.toFixed(2)}</td>
              <td>{reviewed ? <span className="tag good">Reviewed</span> : accepts(r, p.threshold) ? <span className="tag">Accept</span> : <span className="tag warn">Review</span>}</td>
            </tr>;
          })}</tbody>
        </table></div>
        {noise.length > 0 && <button className="noise-toggle" onClick={() => setShowNoise(v => !v)}>
          {showNoise ? 'Hide' : 'Show'} {noise.length} item{noise.length === 1 ? '' : 's'} listed by only one reader
          <small>never accepted; usually OCR noise read as an item</small></button>}
        <footer className="panel-foot"><button disabled={!p.experiment} onClick={() => downloadJSON(`consensus-${p.experiment?.id}.json`, {
          experiment: p.experiment, threshold: p.threshold, method: METHOD_EXPORT,
          fields: rows.map(r => ({ ...r, derivation: derivations.get(r.field), accepted: accepts(r, p.threshold) })),
        })}>Export consensus + audit trail</button></footer>
      </section>

      <FieldDetail key={row.field} {...p} row={row} derivation={derivations.get(row.field)!} label={label} />
    </div>
  </div>;
}

const METHOD_EXPORT = {
  normalization: 'lowercase; non-letter/digit/mark characters → space; script preserved',
  match: `equal after normalization, or identical digit sequence and identical units and RapidFuzz ratio ≥ ${FUZZY_THRESHOLD}, or one reading's content words ⊂ the other's; frequencies compared as doses per day`,
  vote: 'one vote per source, weight 1, for a cluster or for "absent"',
  decision: 's = largest cluster; unanimous if s = n; majority if s > n/2; otherwise conflict (no consensus)',
  uncertainty: 'H = −Σ pᵢ ln pᵢ / ln n over clusters and absent; score = 1 − H',
  acceptance: 'accept if a consensus exists and score ≥ τ',
};

function singleReader(r: AgreementRow) {
  return r.consensus == null && Object.values(r.values).filter(v => v != null).length <= 1;
}

function SafetyPanel({ agreement, label, onSelect }: { agreement: AgreementOutput; label: (id: string) => string; onSelect: (field: string) => void }) {
  if (!agreement.safety) return null;  // result from before safety checks existed
  const flags = agreement.safety;
  const byReader = Object.entries(agreement.safety_by_reader ?? {}).filter(([, f]) => f.length);
  return <section className={`panel safety ${flags.length ? 'has-flags' : ''}`}>
    <header className="panel-head"><span className="step-tag">Checks</span><h2>Clinical safety checks on the proposed record</h2>
      <span className={`tag ${flags.length ? 'bad' : 'good'}`}>{flags.length ? `${flags.length} flag${flags.length === 1 ? '' : 's'}` : 'No flags'}</span></header>
    {flags.length > 0 && <ul className="flags">{flags.map((f, i) => <li key={i} className={f.severity}>
      <span className="sev">{f.severity === 'critical' ? '⚠ Critical' : '△ Warning'}</span>
      <span>{f.message}</span>
      <button className="link" onClick={() => onSelect(f.fields[0])}>Show field</button></li>)}</ul>}
    <p className="caveat">Weekly-only drugs read as daily, mcg drugs written in mg, doses above the usual adult daily maximum, and drugs in a class the patient is allergic to. Checks only raise flags; they never change a value.
      {byReader.length > 0
        ? <> Had a single reader been trusted alone: {byReader.map(([src, f]) => <b key={src}> {label(src)} ({f.length} flag{f.length === 1 ? '' : 's'}: {f.map(x => x.kind.replace(/_/g, ' ')).join(', ')})</b>)}.</>
        : <> No single reader's own record triggers a flag either.</>}</p>
  </section>;
}

function Stat({ k, label, sub, cls }: { k: string | number; label: string; sub?: string; cls?: string }) {
  return <div className={`stat ${cls ?? ''}`}><b>{k}</b><span>{label}</span>{sub && <small>{sub}</small>}</div>;
}

function Method({ sources, excluded, label, threshold }: { sources: { id: string; label: string; recognizer: string; extractor: string; translator: string }[]; excluded: Record<string, string>; label: (id: string) => string; threshold: number }) {
  const extractors = new Set(sources.map(s => s.extractor));
  return <details className="panel method" open>
    <summary><span className="step-tag">§ 3</span><h2>Weighing method</h2><span className="muted small">How a field's value is decided — click to collapse</span></summary>
    <div className="method-body">
      <ol className="method-steps">
        <li><b>Inputs.</b> The English-translated fields from each of the <i>n</i> = {sources.length} successful reading paths.{Object.keys(excluded).length > 0 && <> Excluded: {Object.entries(excluded).map(([id, why]) => `${label(id)} (${why})`).join('; ')}.</>}</li>
        <li><b>Normalize.</b> Lower-case; punctuation and spacing collapsed; script preserved (Devanagari is compared, never erased). Medicines compare on the drug name (dosage form and strength removed); ages on their digits; conditions without bracketed glosses; frequencies on doses per day (“BD” = “1-0-1” = “twice a day”); allergens by synonym (sulfa = sulfonamide).</li>
        <li><b>Cluster.</b> Two readings match if they are equal after normalization, <i>or</i> their digits are identical and their fuzzy similarity is ≥ {FUZZY_THRESHOLD}/100, <i>or</i> one names a subset of the other's words. Numbers and units must both agree: “100 mg” never matches “1000 mg”, and “50 mg” never matches “50 mcg”.</li>
        <li><b>Vote.</b> Each path casts exactly one vote per field — for a cluster, or for ∅ (not found). All weights are 1.</li>
        <li><b>Decide.</b> Support <i>s</i> = size of the largest cluster. <span className="level agree">Unanimous</span> if <i>s</i> = <i>n</i>; <span className="level majority">Majority</span> if <i>s</i> &gt; <i>n</i>/2; otherwise <span className="level conflict">Conflict</span>, and no value is proposed.</li>
        <li><b>Quantify.</b> Normalized vote entropy <code>H = −Σ pᵢ ln pᵢ / ln n</code>, with <i>pᵢ</i> = share of votes for cluster <i>i</i> (∅ included). Score = 1 − H.</li>
        <li><b>Accept.</b> A field is auto-accepted if it has a consensus and score ≥ τ (now {threshold.toFixed(2)}). Everything else goes to human review.</li>
      </ol>
      <div>
        <table className="data-table compact">
          <caption>Voters and weights</caption>
          <thead><tr><th>Path</th><th>Recognition</th><th>Extraction</th><th className="num">w</th></tr></thead>
          <tbody>{sources.map(s => <tr key={s.id}><td>{s.label}</td><td>{s.recognizer}</td><td>{s.extractor}</td><td className="num">1</td></tr>)}</tbody>
        </table>
        <p className="caveat"><b>Limits.</b> {extractors.size < sources.length ? `Only ${extractors.size} distinct extractor${extractors.size === 1 ? '' : 's'} across ${sources.length} paths, so votes are correlated: a shared extractor error can win a vote. ` : ''}H is a descriptive spread measure, not a calibrated probability of correctness.</p>
      </div>
    </div>
  </details>;
}

function FieldDetail(p: Props & { row: AgreementRow; derivation: Derivation; label: (id: string) => string }) {
  const { row, derivation: d, label } = p;
  const vote = voteOf(row);
  const ok = verified(d);
  const accept = accepts(row, p.threshold);
  return <section className="panel field-detail">
    <header className="detail-head">
      <div><span className="step-tag">Field</span><h2>{fieldTitle(row.field)}</h2><code className="path">{row.field}</code></div>
      <div className="detail-verdict"><span className={`level ${row.level} big`}>{LEVEL_LABEL[row.level]}</span>
        <span className={`tag ${accept ? 'good' : 'warn'}`}>{accept ? 'Auto-accepted' : 'Needs review'}</span></div>
    </header>

    <div className="proposed"><span>Proposed value</span><b>{row.consensus ?? '— none (no majority)'}</b></div>

    <h3 className="sub">Votes</h3>
    <VoteBar vote={vote} n={row.n} label={label} />
    <table className="data-table compact votes">
      <thead><tr><th>Path</th><th>Reading (English)</th><th>Cluster</th><th className="num">w</th></tr></thead>
      <tbody>{Object.entries(row.values).map(([src, v]) => {
        const c = vote.clusters.find(c => c.sources.includes(src));
        return <tr key={src} className={row.in_consensus[src] ? 'win' : ''}><td>{label(src)}</td><td>{v ?? <span className="muted">not found</span>}</td>
          <td><span className={`cluster c${c ? vote.clusters.indexOf(c) : 'x'}`}>{c?.key ?? '∅'}</span></td><td className="num">1</td></tr>;
      })}</tbody>
    </table>

    <h3 className="sub">Computation</h3>
    <div className="calc">
      <div><span>n</span><code>{d.n} paths</code></div>
      <div><span>votes</span><code>{d.counts.map(c => `${c.label} = ${c.count}`).join(',  ')}</code></div>
      <div><span>support</span><code>s = {d.support}  →  {d.support === d.n ? `s = n` : d.support > d.n / 2 ? `s > n/2 = ${(d.n / 2).toFixed(1)}` : `s ≤ n/2 = ${(d.n / 2).toFixed(1)}`}  →  {LEVEL_LABEL[d.level]}</code></div>
      <div><span>entropy</span><code>H = −[{entropyTerms(d)}] / ln {d.n} = {d.entropy.toFixed(3)}</code></div>
      <div><span>score</span><code>1 − H = {d.score.toFixed(3)}  {row.consensus === null ? '·  no consensus → review' : d.score >= p.threshold ? `≥ τ = ${p.threshold.toFixed(2)} → accept` : `< τ = ${p.threshold.toFixed(2)} → review`}</code></div>
    </div>
    <p className={`verify ${ok ? 'good' : 'bad'}`}>{ok ? '✓' : '!'} Re-derived in the browser from the vote: support {d.checks.support ? 'matches' : 'differs'}, level {d.checks.level ? 'matches' : 'differs'}, H {d.checks.entropy ? 'matches' : `differs (pipeline reported ${row.entropy})`}.
      {vote.reconstructed && ' Clusters were rebuilt from an older cached result — rerun without the cache for the pipeline\'s own clustering.'}</p>

    {row.diagnosis && row.level !== 'agree' && <div className="diagnosis"><h3 className="sub">Why they disagree</h3>
      <p><b>{row.diagnosis.label}.</b> {row.diagnosis.explanation} {row.diagnosis.detail && <span className="muted">{row.diagnosis.detail.replace(/extract_\w+/g, m => label(m))}</span>}</p>
      <p className="caveat">Rule-based explanation (conflict_diagnosis.py), checked in a fixed order; it labels the disagreement, it does not resolve it.</p></div>}

    <Evidence {...p} />
    <Decision {...p} />
  </section>;
}

function VoteBar({ vote, n, label }: { vote: Vote; n: number; label: (id: string) => string }) {
  return <div className="votebar" role="img" aria-label="Vote distribution">
    {vote.clusters.map((c, i) => <div key={c.key} className={`seg-${Math.min(i, 3)}`} style={{ flexGrow: c.sources.length }} title={c.sources.map(label).join(', ')}>
      <b>{c.key}</b><span>{c.value}</span><small>{c.sources.length}/{n}</small></div>)}
    {vote.absent.length > 0 && <div className="seg-absent" style={{ flexGrow: vote.absent.length }} title={vote.absent.map(label).join(', ')}><b>∅</b><span>not found</span><small>{vote.absent.length}/{n}</small></div>}
  </div>;
}

function Evidence({ graph, row, experiment, onRetry, retryState, retryRunning, retryField }: Props & { row: AgreementRow }) {
  const ocrIds = ['ocr_doctr', 'ocr_easyocr_hindi', 'ocr_paddle_devanagari', 'ocr_surya_devanagari'].filter(id => graph.output[id]);
  const [ocr, setOcr] = useState(ocrIds[0] ?? 'ocr_doctr');
  const [region, setRegion] = useState<Region | null>(null);
  const [error, setError] = useState('');
  const condition = graph.output.condition as { conditioned_image_png_base64?: string } | undefined;
  const image = condition?.conditioned_image_png_base64 ? `data:image/png;base64,${condition.conditioned_image_png_base64}` : null;
  const boxes = evidenceBoxes(graph, ocr).filter(b => matchesEvidence(b.text, row));
  const retryRows = agreementFrom(retryState ?? { status: {}, output: {}, error: {}, cached: {} })?.rows ?? [];
  async function retry() {
    if (!region || !image) return; setError('');
    try { onRetry(await cropImage(image, region), row.field, region); } catch (e) { setError(String(e)); }
  }
  return <details className="evidence">
    <summary><h3 className="sub">Evidence on the page</h3><span className="muted small">{image ? `${boxes.length} candidate OCR box${boxes.length === 1 ? '' : 'es'}` : 'no conditioned image'}</span></summary>
    {ocrIds.length > 0 && <label className="field-label inline">Highlight boxes from <select value={ocr} onChange={e => setOcr(e.target.value)}>{ocrIds.map(id => <option key={id} value={id}>{id.replace('ocr_', '')}</option>)}</select></label>}
    <p className="caveat">Boxes are OCR words whose text appears in a reading — candidate evidence, not verified attribution. Vision models give no boxes. Drag on the page to select a region and re-read it at 2×.</p>
    {image && <CropSelector image={image} boxes={boxes} region={region} onRegion={setRegion} />}
    <div className="retry-row"><button className="primary" disabled={!region || region.w < .005 || retryRunning || !experiment} onClick={retry}>{retryRunning ? 'Re-reading crop…' : 'Re-read selected region'}</button>{error && <span className="bad-text small">{error}</span>}</div>
    {retryState && <div className="retry-out">{retryField !== row.field && <p className="muted small">Last region re-read was for {fieldTitle(retryField ?? '')}.</p>}
      {Object.entries(retryState.error).map(([id, message]) => <p className="bad-text small" key={id}>{id}: {message}</p>)}
      {retryRunning ? <p className="muted small">Running {Object.entries(retryState.status).filter(([, st]) => st === 'running').map(([id]) => id).join(', ') || 'pipeline'}…</p> : retryRows.length
      ? <table className="data-table compact"><tbody>{retryRows.map(r => <tr key={r.field}><td>{r.field}</td><td>{r.consensus ?? 'unresolved'}</td><td className="num">{r.support}/{r.n}</td></tr>)}</tbody></table>
      : <p className="muted small">No comparable fields in the crop. Try a larger region.</p>}</div>}
  </details>;
}

function Decision({ row, experiment, onReview }: Props & { row: AgreementRow }) {
  const reviewed = experiment?.reviews[row.field];
  const [value, setValue] = useState(reviewed?.value ?? candidate(row));
  const review = (decision: Review['decision']) => onReview(row.field, { decision, value: decision === 'corrected' ? value : candidate(row), original: row.consensus, at: new Date().toISOString() });
  return <div className="decision" data-demo="review">
    <h3 className="sub">Human decision</h3>
    <p className="caveat">Check the value against the page or your answer key. The original prediction is always kept next to the label.</p>
    <div className="decision-row">
      <input aria-label="Corrected value" value={value} onChange={e => setValue(e.target.value)} />
      <button disabled={!experiment} onClick={() => review('correct')}>Correct</button>
      <button disabled={!experiment} onClick={() => review('incorrect')}>Wrong</button>
      <button className="primary" disabled={!experiment || !value.trim()} onClick={() => review('corrected')}>Save correction</button>
    </div>
    {reviewed && <p className="good-text small">Recorded: {reviewed.decision}{reviewed.decision === 'corrected' ? ` → “${reviewed.value}”` : ''}.</p>}
  </div>;
}

function CropSelector({ image, boxes, region, onRegion }: { image: string; boxes: Region[]; region: Region | null; onRegion: (r: Region) => void }) {
  const start = useRef<{ x: number; y: number } | null>(null);
  const pos = (e: PointerEvent<HTMLDivElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)), y: Math.max(0, Math.min(1, (e.clientY - b.top) / b.height)) };
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return; const q = pos(e); const a = start.current;
    onRegion({ x: Math.min(a.x, q.x), y: Math.min(a.y, q.y), w: Math.abs(q.x - a.x), h: Math.abs(q.y - a.y) });
  };
  return <div className="evidence-image" onPointerDown={e => { start.current = pos(e); e.currentTarget.setPointerCapture(e.pointerId); onRegion({ ...start.current, w: 0, h: 0 }); }} onPointerMove={move} onPointerUp={e => { move(e); start.current = null; }} onPointerCancel={() => { start.current = null; }}>
    <img src={image} alt="Conditioned page with candidate OCR matches" draggable={false} />
    {boxes.map((b, i) => <span key={i} className="evidence-box" style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }} />)}
    {region && <span className="crop-box" style={{ left: `${region.x * 100}%`, top: `${region.y * 100}%`, width: `${region.w * 100}%`, height: `${region.h * 100}%` }} />}
    <button className="select-page" onPointerDown={e => e.stopPropagation()} onClick={() => onRegion({ x: 0, y: 0, w: 1, h: 1 })}>Select whole page</button>
  </div>;
}

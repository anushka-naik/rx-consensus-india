import { accepts, downloadJSON, isDegraded, type Experiment } from './experiments';

export function ExperimentResults({ experiments, active }: { experiments: Experiment[]; active: Experiment | undefined }) {
  const reviewed = experiments.flatMap(e => (e.agreement?.rows ?? []).filter(r => e.reviews[r.field]).map(r => ({ row: r, review: e.reviews[r.field] })));
  const unanimous = reviewed.filter(x => x.row.level === 'agree');
  const wrongUnanimous = unanimous.filter(x => x.review.decision !== 'correct');
  return <div className="results-layout">
    <section className="lab-card">
      <div className="section-top"><div><span className="step-tag">§ 4</span><h2>Session results</h2></div><button disabled={!experiments.length} onClick={() => downloadJSON('extraction-experiments.json', { exportedAt: new Date().toISOString(), experiments, note: 'Session observations. Repeated runs and crops are not independent documents. Accuracy uses manual labels only.' })}>Export experiments</button></div>
      <div className="metric-grid"><div><strong>{experiments.length}</strong><span>completed runs</span></div><div><strong>{reviewed.length}</strong><span>labeled field predictions</span></div><div><strong>{unanimous.length ? `${Math.round(wrongUnanimous.length / unanimous.length * 100)}%` : '—'}</strong><span>unanimous but wrong*</span></div><div><strong>{active ? `${active.seconds.toFixed(1)}s` : '—'}</strong><span>last full-page run</span></div></div>
      <p className="small muted">*{wrongUnanimous.length} wrong / {unanimous.length} labeled unanimous predictions. Shared MedGemma errors can survive agreement. These session statistics are descriptive; repeated variants of a page are not independent samples.</p>
      <h3>Fig. 2 · Auto-acceptance coverage vs. threshold τ (latest run)</h3><PolicyCurve experiment={active} />
    </section>
    <section className="lab-card">
      <span className="step-tag">Table 3</span><h2>Run log</h2>
      {!experiments.length ? <div className="empty-state"><p>Run a clean baseline, then a degraded variation.</p><p className="small muted">Settings, enabled branches, cache use, field votes, and manual reviews are captured for export.</p></div> : <div className="table-scroll"><table className="run-table"><thead><tr><th>Page / time</th><th>Conditions</th><th>Branches</th><th>Duration</th><th>Saved steps</th><th>Agree / majority / conflict</th><th>Errors</th></tr></thead><tbody>
        {[...experiments].reverse().map(e => <tr key={e.id}><td><b>{e.page}</b><small>{new Date(e.startedAt).toLocaleTimeString()} · {e.id.slice(0, 8)}{e.retryOf ? ' · crop retry' : ''} · {e.outputConfig?.structured === false ? 'plain text' : 'JSON'}</small><details><summary>View outputs & template</summary><pre>{JSON.stringify({ outputConfig: e.outputConfig, outputs: e.outputs ?? e.extractions, failures: e.failures, failureDetails: e.failureDetails }, null, 2)}</pre></details></td><td>{isDegraded(e.settings) ? `Blur ${e.settings.blur}px · shadow ${e.settings.shadow}% · ${e.settings.rotation}° · JPEG ${e.settings.quality}% · hidden ${e.settings.occlusion}%` : 'Clean baseline'}</td><td>{e.enabled.filter(id => id.startsWith('extract_')).length} extraction paths</td><td>{e.seconds.toFixed(1)}s</td><td>{e.cached}/{e.completed}</td><td>{e.agreement ? `${e.agreement.summary.agree} / ${e.agreement.summary.majority} / ${e.agreement.summary.conflict}` : 'No comparison'}</td><td>{e.errors}</td></tr>)}
      </tbody></table></div>}
      <p className="small muted">Compare runs with the same page, enabled branches, and output template. Saved results affect timing. History is kept for this browser session; export it before reloading.</p>
    </section>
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
    {[0, .5, 1].map(v => <g key={v}><line x1="40" x2="530" y1={140 - v * 110} y2={140 - v * 110} stroke="var(--rule)" /><text x="8" y={144 - v * 110} fontSize="11" fill="var(--muted)">{v * 100}%</text></g>)}
    <polyline points={points.map(p => `${40 + p.threshold * 490},${140 - p.coverage * 110}`).join(' ')} fill="none" stroke="var(--accent)" strokeWidth="2.5" />
    {points.filter(p => p.accuracy !== null).map(p => <circle key={p.threshold} cx={40 + p.threshold * 490} cy={140 - p.accuracy! * 110} r="3" fill="var(--agree)"><title>Threshold {p.threshold.toFixed(2)}: {Math.round(p.accuracy! * 100)}% correct among {p.labeled} labeled accepted fields</title></circle>)}
    <text x="40" y="165" fontSize="11" fill="var(--muted)">0 · permissive</text><text x="430" y="165" fontSize="11" fill="var(--muted)">1 · strict threshold</text>
  </svg><p className="small muted"><span className="legend indigo" />Accepted coverage <span className="legend teal" />Accuracy among manually labeled accepted fields. Unlabeled predictions are excluded from accuracy.</p></div>;
}

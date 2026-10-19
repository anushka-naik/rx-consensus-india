import { downloadJSON, isDegraded, type Experiment } from './experiments';
import { PolicyCurve } from './ReviewWorkspace';

export function ExperimentResults({ experiments, active }: { experiments: Experiment[]; active: Experiment | undefined }) {
  const reviewed = experiments.flatMap(e => (e.agreement?.rows ?? []).filter(r => e.reviews[r.field]).map(r => ({ row: r, review: e.reviews[r.field] })));
  const unanimous = reviewed.filter(x => x.row.level === 'agree');
  const wrongUnanimous = unanimous.filter(x => x.review.decision !== 'correct');
  return <div className="results-layout">
    <section className="lab-card">
      <div className="section-top"><div><span className="eyebrow">03 / Experiment notebook</span><h2>Measure the failure modes.</h2></div><button disabled={!experiments.length} onClick={() => downloadJSON('extraction-experiments.json', { exportedAt: new Date().toISOString(), experiments, note: 'Session observations. Repeated runs and crops are not independent documents. Accuracy uses manual labels only.' })}>Export experiments</button></div>
      <div className="metric-grid"><div><strong>{experiments.length}</strong><span>completed runs</span></div><div><strong>{reviewed.length}</strong><span>labeled field predictions</span></div><div><strong>{unanimous.length ? `${Math.round(wrongUnanimous.length / unanimous.length * 100)}%` : '—'}</strong><span>unanimous but wrong*</span></div><div><strong>{active ? `${active.seconds.toFixed(1)}s` : '—'}</strong><span>last full-page run</span></div></div>
      <p className="small muted">*{wrongUnanimous.length} wrong / {unanimous.length} labeled unanimous predictions. Shared MedGemma errors can survive agreement. These session statistics are descriptive; repeated variants of a page are not independent samples.</p>
      <h3>Acceptance versus review workload</h3><PolicyCurve experiment={active} />
    </section>
    <section className="lab-card">
      <span className="eyebrow">Run history</span><h3>Same page. Different conditions.</h3>
      {!experiments.length ? <div className="empty-state"><p>Run a clean baseline, then a degraded variation.</p><p className="small muted">Settings, enabled branches, cache use, field votes, and manual reviews are captured for export.</p></div> : <div className="table-scroll"><table className="run-table"><thead><tr><th>Page / time</th><th>Conditions</th><th>Branches</th><th>Duration</th><th>Saved steps</th><th>Agree / majority / conflict</th><th>Errors</th></tr></thead><tbody>
        {[...experiments].reverse().map(e => <tr key={e.id}><td><b>{e.page}</b><small>{new Date(e.startedAt).toLocaleTimeString()} · {e.id.slice(0, 8)}{e.retryOf ? ' · crop retry' : ''} · {e.outputConfig?.structured === false ? 'plain text' : 'JSON'}</small><details><summary>View outputs & template</summary><pre>{JSON.stringify({ outputConfig: e.outputConfig, outputs: e.outputs ?? e.extractions, failures: e.failures, failureDetails: e.failureDetails }, null, 2)}</pre></details></td><td>{isDegraded(e.settings) ? `Blur ${e.settings.blur}px · shadow ${e.settings.shadow}% · ${e.settings.rotation}° · JPEG ${e.settings.quality}% · hidden ${e.settings.occlusion}%` : 'Clean baseline'}</td><td>{e.enabled.filter(id => id.startsWith('extract_')).length} extraction paths</td><td>{e.seconds.toFixed(1)}s</td><td>{e.cached}/{e.completed}</td><td>{e.agreement ? `${e.agreement.summary.agree} / ${e.agreement.summary.majority} / ${e.agreement.summary.conflict}` : 'No comparison'}</td><td>{e.errors}</td></tr>)}
      </tbody></table></div>}
      <p className="small muted">Compare runs with the same page, enabled branches, and output template. Saved results affect timing. History is kept for this browser session; export it before reloading.</p>
    </section>
  </div>;
}

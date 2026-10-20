import type { BlockMeta, InferenceAttempt } from './api';
import type { GraphState } from './PipelineGraph';
import { agreementFrom, downloadJSON, type Experiment } from './experiments';
import { FailureNotice, InferenceNotice } from './InferenceNotice';
import { blockCopy } from './blockCopy';

export function RunOutputs({ state, experiment, blocks, running, onReview, onHistory, onUseOcr, onBaseline }: {
  state: GraphState; experiment: Experiment | undefined; blocks: BlockMeta[]; running: boolean;
  onReview: () => void; onHistory: () => void; onUseOcr: () => void; onBaseline?: () => void;
}) {
  const outputBlocks = blocks.filter(b => b.kind === 'ocr' || b.kind === 'extract');
  const available = outputBlocks.filter(b => state.status[b.id] || state.output[b.id]);
  const agreement = agreementFrom(state);
  return <section id="stress-output" className="lab-card stress-output" aria-label="Pipeline output" aria-live="polite">
    <div className="section-top"><div><span className="eyebrow">Full-page comparison output</span><h3>{running ? 'Reading the experiment input…' : experiment ? `Results · ${experiment.page}` : 'Your results appear here'}</h3></div>
      <div className="preset-row"><button disabled={!agreement?.rows.length} onClick={onReview}>Open evidence & review →</button><button onClick={onHistory}>Experiment history →</button><button disabled={!experiment} onClick={() => downloadJSON(`run-${experiment?.id}.json`, experiment)}>Download this run</button></div>
    </div>
    {experiment && <p className="small muted">{experiment.outputConfig?.structured === false ? 'Plain text' : 'Structured JSON'} · {experiment.seconds.toFixed(1)}s · {experiment.cached} saved steps · run {experiment.id.slice(0, 8)}. Outputs reflect this run’s settings.</p>}
    {agreement?.note && <p className="small muted">{agreement.note}</p>}
    {agreement && <div className="run-verdicts"><span className="good-text">{agreement.summary.agree} agree</span><span>{agreement.summary.majority} majority</span><span className="error-text">{agreement.summary.conflict} conflict</span></div>}
    {!available.length && <p className="muted">Run a clean baseline or a variation. OCR text and MedGemma output will appear below as each branch finishes.</p>}
    <div className="run-output-grid">{available.map(block => {
      const output = state.output[block.id] as { text?: string; fields?: unknown; error?: string; skipped_reason?: string; inference?: InferenceAttempt[] } | undefined;
      const error = state.error[block.id] ?? output?.error;
      return <article className="reading-output" key={block.id}>
        <div className="section-top"><h4>{blockCopy(block).title}</h4><span className={`pill ${['model_repetition', 'model_incomplete'].includes(state.failureDetails?.[block.id]?.code ?? '') ? 'warn' : ''}`}>{['model_repetition', 'model_incomplete'].includes(state.failureDetails?.[block.id]?.code ?? '') ? 'Unavailable' : state.status[block.id]}{state.cached[block.id] ? ' · saved' : ''}</span></div>
        {error ? <FailureNotice message={error} details={state.failureDetails?.[block.id]} /> : output ? <pre>{output.text ?? (output.fields != null ? JSON.stringify(output.fields, null, 2) : output.skipped_reason ?? 'No output detected.')}</pre> : <p className="small muted">{state.detail?.[block.id] ?? 'Waiting for this branch…'}</p>}
        {['model_repetition', 'model_incomplete'].includes(state.failureDetails?.[block.id]?.code ?? '') && block.id.endsWith('_image') && <div className="preset-row">{onBaseline && <button disabled={running} onClick={onBaseline}>Run clean baseline →</button>}<button disabled={running} onClick={onUseOcr}>Switch to OCR-only mode →</button></div>}
        {!error && <InferenceNotice attempts={output?.inference} />}
      </article>;
    })}</div>
  </section>;
}

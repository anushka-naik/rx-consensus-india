import type { FailureDetails, InferenceAttempt } from './api';

export function InferenceNotice({ attempts }: { attempts?: InferenceAttempt[] }) {
  if (!attempts?.some(a => a.outcome === 'repetition_abort')) return null;
  return <div className="inference-notice"><p className="small">Recovered after a repetition abort. A second attempt completed with different sampling. Verify this reading against the page.</p><details><summary>Inference attempts</summary><pre>{JSON.stringify(attempts, null, 2)}</pre></details></div>;
}

export function FailureNotice({ message, details }: { message: string; details?: FailureDetails }) {
  const repetition = details?.code === 'model_repetition';
  const incomplete = details?.code === 'model_incomplete';
  return <div>
    {(repetition || incomplete) && <h4>Reading unavailable</h4>}
    <p className="error-text small">{message}</p>
    <p className="small muted">{(repetition || incomplete)
      ? 'The model could not produce a stable reading of this input. OCR results remain available. Inspect those readings or try a smaller, clearer crop; repeated full-page retries may keep failing.'
      : 'Completed branches are preserved. Enable saved results and run again to reuse successful steps.'}</p>
    {details?.partialOutput && <details className="failed-reading"><summary>Inspect incomplete model output</summary><p className="small muted">Unverified partial text from the aborted attempt. Excluded from field agreement and accepted readings.</p><pre>{details.partialOutput}</pre></details>}
    {details?.inference?.length ? <details className="failed-reading"><summary>Inference attempts</summary><pre>{JSON.stringify(details.inference, null, 2)}</pre></details> : null}
  </div>;
}

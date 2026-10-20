import { downloadJSON } from './experiments';

export interface LineExtraction {
  fields: Record<string, unknown>; proposed_fields: Record<string, unknown>;
  support: { path: string; proposed: unknown; supported: boolean; line_spans: string[][] }[];
  model: string; policy: 'reviewed' | 'draft'; note: string;
}
export interface LineOutputSnapshot {
  transcript: string; inputNote: string; recognizer: string;
  reviewed: number; total: number; extraction: LineExtraction | null;
}
export function LineOutput({ output, onRead }: { output: LineOutputSnapshot | null; onRead: () => void }) {
  return <section className="lab-card line-output" aria-label="Line reading output">
    <div className="section-top"><div><span className="eyebrow">Line-first output</span><h2>Document transcript & fields</h2></div><div className="preset-row"><button onClick={onRead}>Read & review lines →</button><button disabled={!output} onClick={() => downloadJSON('line-output.json', output)}>Download output</button></div></div>
    {!output ? <p className="muted">Detect and read lines to produce a transcript. Then extract a draft or extract from reviewed lines.</p> : <>
      <p className="small muted">{output.inputNote} · {output.recognizer} · {output.reviewed}/{output.total} lines reviewed</p>
      <div className="segmentation-layout"><article><h3>Transcript</h3><p className="small muted">Includes unreviewed OCR and any manual corrections, in the current reading order.</p><pre>{output.transcript || 'No readable text.'}</pre></article><article><h3>Extracted fields</h3>
        {output.extraction ? <><p><span className="pill warn">Unverified predictions</span> · {output.extraction.model} · {output.extraction.policy === 'draft' ? 'All readable lines' : 'Reviewed lines only'}</p><pre>{JSON.stringify(output.extraction.fields, null, 2)}</pre><p className="small muted">{output.extraction.note}</p>
          <details><summary>Source support & withheld values</summary><table><thead><tr><th>Field</th><th>Proposed value</th><th>Source occurrence</th></tr></thead><tbody>{output.extraction.support.map(item => <tr key={item.path}><td>{item.path}</td><td>{String(item.proposed)}</td><td>{item.supported ? item.line_spans.map(ids => ids.join('–')).join(', ') : 'Withheld: no matching text'}</td></tr>)}</tbody></table></details></> : <p className="muted">No current extraction. Choose a model in Line reading and extract fields. Editing lines clears the previous extraction.</p>}
      </article></div>
    </>}
  </section>;
}

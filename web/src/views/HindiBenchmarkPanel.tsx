import { useEffect, useState } from 'react';
import { fetchHindiHW, type HindiHWResult, type RateCI } from '../api';
import { BarChart, CoverageCurve, Heatmap } from '../charts';
import { downloadJSON } from '../experiments';
import { LEVEL_LABEL } from '../consensus';

/** External benchmark: the app's Devanagari readers on real handwritten Hindi
 *  words (IIIT-INDIC-HW-WORDS test split). Results are precomputed by
 *  scripts/run_hindi_hw_benchmark.py; this panel only reads them. */

const pct = (v: number | null | undefined, d = 0) => v == null ? '—' : `${(v * 100).toFixed(d)}%`;
const ci = (c: [number, number] | null | undefined) => c ? `${pct(c[0], 1)}–${pct(c[1], 1)}` : '—';
const fmtRate = (r: RateCI) => `${pct(r.rate, 1)} (${r.k}/${r.n})`;

let memo: HindiHWResult | null | undefined;

export function HindiBenchmarkPanel({ threshold }: { threshold: number }) {
  const [res, setRes] = useState<HindiHWResult | null | undefined>(memo);
  const [error, setError] = useState('');
  useEffect(() => {
    if (memo !== undefined) return;
    fetchHindiHW().then(r => { memo = r; setRes(r); }).catch(e => setError(String(e)));
  }, []);
  if (error) return <p className="bad-text">{error}</p>;
  if (res === undefined) return <p className="muted">Loading benchmark results…</p>;
  if (res === null) return <div className="empty"><h2>Not computed yet</h2>
    <p>Run <code>python scripts/run_hindi_hw_benchmark.py prepare</code>, then <code>run</code> and <code>score</code>. Results are saved to <code>data/benchmarks/hindi_hw_results.json</code>.</p></div>;

  return <Results res={res} threshold={threshold} />;
}

function Results({ res, threshold }: { res: HindiHWResult; threshold: number }) {
  const [mode, setMode] = useState<'open' | 'lexicon'>('open');
  const lex = mode === 'lexicon' && res.lexicon ? res.lexicon : null;
  const t = lex ? lex.test : res.test;
  const devAcc = lex ? lex.dev_word_accuracy : res.dev_word_accuracy;
  const ids = Object.keys(res.readers);
  const label = (id: string) => res.readers[id] ?? id;
  const best = lex ? lex.best_reader_on_dev : res.best_reader_on_dev;
  const decided = t.consensus.accepted;
  const byAcc = [...ids].sort((a, b) => (t.readers[b].word_accuracy.rate ?? 0) - (t.readers[a].word_accuracy.rate ?? 0));
  const find = (a: string, b: string) => t.pairwise.find(p => (p.a === a && p.b === b) || (p.a === b && p.b === a));
  const fb = t.fallback;
  const sel = t.consensus.selective_accuracy;
  const examples = t.examples.filter(e => e.level !== 'conflict').slice(0, 6).concat(t.examples.filter(e => e.level === 'conflict').slice(0, 6));

  return <>
    {res.lexicon && <div className="condition-bar">
      <div className="seg"><button className={mode === 'open' ? 'on' : ''} onClick={() => setMode('open')}>Open vocabulary</button>
        <button className={mode === 'lexicon' ? 'on' : ''} onClick={() => setMode('lexicon')}>Closed vocabulary (lexicon)</button></div>
      <p className="caveat">{lex
        ? `Each reading is replaced by the nearest word (edit distance) in the full vocabulary of the split (${lex.vocabulary.test.toLocaleString()} test words), the standard “full lexicon” setting, and the analogue of the app snapping a drug name to its drug list.`
        : 'Each reading is scored exactly as returned, after Unicode normalization: the strictest setting.'}</p>
    </div>}
    <section className="stats">
      <div className="stat"><b>{t.n}</b><span>test words</span><small>random sample of {res.dataset.sample.test_split_size.toLocaleString()} (official test split)</small></div>
      <div className="stat"><b>{pct(t.readers[best].word_accuracy.rate, 1)}</b><span>best single reader</span><small>{label(best)}, chosen on dev · 95% CI {ci(t.readers[best].word_accuracy.ci)}</small></div>
      <div className="stat agree"><b>{decided ? pct(sel.rate, 1) : '—'}</b><span>accuracy when a majority agrees</span><small>{decided ? `${sel.k}/${sel.n} accepted words · CI ${ci(sel.ci)}` : 'no word reached a majority'}</small></div>
      <div className="stat"><b>{pct(t.consensus.coverage, 1)}</b><span>words auto-accepted</span><small>the rest go to review</small></div>
      <div className="stat"><b>{pct(t.oracle_any_reader.rate, 1)}</b><span>some reader is right</span><small>upper bound for any vote</small></div>
    </section>

    <div className="analysis-grid">
      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 10</span><h2>Word accuracy per reader</h2></header>
        <BarChart caption="Exact-match word accuracy per reader on handwritten Hindi" bars={[
          ...(fb ? [{ key: 'fallback', label: 'Consensus, else best reader', strong: true, value: fb.word_accuracy.rate,
            sub: `${fb.word_accuracy.k}/${fb.word_accuracy.n}`,
            detail: <><b>Consensus, else {label(fb.reader)}</b><br />95% CI {ci(fb.word_accuracy.ci)}<br />{fb.flagged_for_review} words flagged for review</> }] : []),
          ...byAcc.map(id => { const s = t.readers[id]; return {
            key: id, label: label(id), value: s.word_accuracy.rate, sub: `${s.word_accuracy.k}/${s.word_accuracy.n}`,
            detail: <><b>{label(id)}</b><br />95% CI {ci(s.word_accuracy.ci)}<br />CER {s.cer.mean?.toFixed(3)} · answered {s.answered}/{t.n}</> }; }),
        ]} />
        <p className="caveat">Exact match after normalization (NFC, Devanagari characters only). Hover for 95% Wilson intervals.</p>
      </section>

      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 11</span><h2>Does agreement predict correctness?</h2></header>
        <BarChart bars={(['agree', 'majority'] as const).map(l => { const v = t.by_level[l]; return {
          key: l, label: LEVEL_LABEL[l], sub: `${v.items} words`, value: v.decided ? v.correct / v.decided : null,
          detail: <><b>{LEVEL_LABEL[l]}</b><br />{v.correct} of {v.decided} accepted words correct</> }; })} />
        <p className="caveat">Accuracy of the accepted value, by agreement level, against the base rate of {pct(t.readers[best].word_accuracy.rate)} for the best reader alone. {t.by_level.conflict.items} of {t.n} words had no majority and went to review{decided === 0 ? ': the readers almost never give the same word, so the vote abstains instead of guessing' : ''}.</p>
        <CoverageCurve points={t.curve} tau={threshold} />
      </section>

      <section className="panel">
        <header className="panel-head"><span className="step-tag">Fig. 12</span><h2>Agreement between readers</h2></header>
        <Heatmap sources={ids} label={label} rate={(a, b) => find(a, b)?.rate ?? null}
          detail={(a, b) => { const p = find(a, b); return <><b>{label(a)} × {label(b)}</b><br />{p ? `${p.agree} of ${p.compared} words identical` : 'never compared'}</>; }} />
        <p className="caveat">Of the words at least one of the two readers answered, the share where both gave the identical string.</p>
      </section>
    </div>

    <section className="panel flush">
      <header className="panel-head"><span className="step-tag">Table 7</span><h2>Readers on handwritten Hindi (test split)</h2></header>
      <div className="table-scroll"><table className="data-table compact">
        <thead><tr><th>Reader</th><th className="num">Word accuracy</th><th className="num">95% CI</th><th className="num">CER ↓</th><th className="num">95% CI</th><th className="num">Answered</th><th className="num">Dev accuracy</th><th className="num">Median s/word</th></tr></thead>
        <tbody>
          {byAcc.map(id => { const s = t.readers[id]; return <tr key={id} className={id === best ? 'win' : ''}>
            <td><b>{label(id)}</b>{id === best && <span className="tag good">best on dev</span>}</td>
            <td className="num">{fmtRate(s.word_accuracy)}</td><td className="num">{ci(s.word_accuracy.ci)}</td>
            <td className="num">{s.cer.mean?.toFixed(3)}</td><td className="num">{s.cer.ci ? `${s.cer.ci[0].toFixed(3)}–${s.cer.ci[1].toFixed(3)}` : '—'}</td>
            <td className="num">{s.answered}/{t.n}</td><td className="num">{pct(devAcc[id], 1)}</td>
            <td className="num">{s.median_seconds ?? '—'}</td></tr>; })}
        </tbody>
      </table></div>
      <p className="foot">CER = character edit distance ÷ length of the true word; no answer counts as CER 1{lex ? ', measured after snapping to the lexicon' : ''}. {Object.entries(res.excluded).map(([k, v]) => <span key={k}>Not run: <b>{k}</b> ({v}) </span>)}{res.failed && res.failed.test.length + res.failed.dev.length > 0 && <span>Left out: {res.failed.test.length} test and {res.failed.dev.length} dev words ({res.failed.note})</span>}</p>
    </section>

    <section className="panel flush">
      <header className="panel-head"><span className="step-tag">Table 8</span><h2>Decision rules on handwritten Hindi</h2></header>
      <div className="table-scroll"><table className="data-table compact">
        <thead><tr><th>Rule</th><th className="num">Words decided</th><th className="num">Accuracy of decided</th><th className="num">95% CI</th><th className="num">Accuracy over all</th></tr></thead>
        <tbody>
          <tr className="win"><td><b>Strict majority</b><span className="tag good">used</span><small>More than half of all readers give the identical word.</small></td>
            <td className="num">{t.consensus.accepted} ({pct(t.consensus.coverage, 1)})</td><td className="num">{decided ? fmtRate(sel) : '—'}</td><td className="num">{ci(sel.ci)}</td><td className="num">{pct(t.consensus.accuracy_over_all.rate, 1)}</td></tr>
          <tr><td><b>Present-only majority</b><small>At least two, and more than half of those that answered.</small></td>
            <td className="num">{t.present_consensus.accepted} ({pct(t.present_consensus.coverage, 1)})</td><td className="num">{fmtRate(t.present_consensus.selective_accuracy)}</td><td className="num">{ci(t.present_consensus.selective_accuracy.ci)}</td><td className="num">{pct(t.present_consensus.accuracy_over_all.rate, 1)}</td></tr>
          {fb && <tr><td><b>Consensus, else {label(fb.reader)}</b><small>Full coverage; non-consensus words are flagged.</small></td>
            <td className="num">{t.n} (100%)</td><td className="num">{fmtRate(fb.word_accuracy)}</td><td className="num">{ci(fb.word_accuracy.ci)}</td><td className="num">{pct(fb.word_accuracy.rate, 1)}</td></tr>}
          <tr><td><b>{label(best)} alone</b><small>Best single reader, chosen on the dev split.</small></td>
            <td className="num">{t.n} (100%)</td><td className="num">{fmtRate(t.readers[best].word_accuracy)}</td><td className="num">{ci(t.readers[best].word_accuracy.ci)}</td><td className="num">{pct(t.readers[best].word_accuracy.rate, 1)}</td></tr>
        </tbody>
      </table></div>
      {fb && <p className="foot">Exact McNemar test, “consensus, else {label(fb.reader)}” vs {label(fb.reader)} alone: {fb.mcnemar.combo_only} words only the combination got right, {fb.mcnemar.reader_only} only the reader did; p = {fb.mcnemar.p.toPrecision(2)}.</p>}
    </section>

    <section className="panel flush">
      <header className="panel-head"><span className="step-tag">Table 9</span><h2>Examples from the test split</h2><span className="muted small">first agreeing and first conflicting words in the sample</span></header>
      <div className="table-scroll"><table className="data-table compact">
        <thead><tr><th>Truth</th>{ids.map(id => <th key={id}>{label(id)}</th>)}<th>Vote</th></tr></thead>
        <tbody>{examples.map(e => <tr key={e.id}>
          <td lang="hi"><b>{e.truth}</b></td>
          {ids.map(id => <td key={id} lang="hi" className={e.preds[id] === e.truth ? 'good-text' : e.preds[id] ? '' : 'muted'}>{e.preds[id] ?? '∅'}</td>)}
          <td>{LEVEL_LABEL[e.level]}{e.consensus && <> → <span lang="hi" className={e.consensus_correct ? 'good-text' : 'bad-text'}>{e.consensus}</span></>}</td>
        </tr>)}</tbody>
      </table></div>
    </section>

    <section className="panel method-note">
      <h3>Dataset and protocol</h3>
      <p><b>{res.dataset.name}.</b> {res.dataset.citation} Real handwriting by many writers; one word per image with a human transcription. Copy used: <a href={res.dataset.copy} target="_blank" rel="noreferrer">Hugging Face parquet</a>; original: <a href={res.dataset.url} target="_blank" rel="noreferrer">CVIT, IIIT Hyderabad</a>.</p>
      <p>Seeded random samples (seed {res.dataset.sample.seed}): {res.dataset.sample.dev} words from the validation split (dev, used only to choose the best single reader) and {res.dataset.sample.test} from the test split, scored once. Each reader runs through the same function the app uses; crops are converted to grayscale with a white margin and otherwise unchanged. The vote is the app's rule: one vote per reader, weight 1, “no answer” counts as a vote, and a value needs more than half of all readers. Intervals: 95% Wilson score intervals for accuracies; 95% percentile bootstrap (2,000 resamples) for mean CER. Code: <code>scripts/run_hindi_hw_benchmark.py</code>, <code>src/pipeline/word_benchmark.py</code>.</p>
      <p className="caveat">This measures word recognition, not prescription understanding: the words are general Hindi vocabulary, not medical terms, and no drug lexicon is applied. It is the public evidence for the weakest stage of the pipeline; the generated prescription pages remain the end-to-end test, because no public, labelled Indian handwritten prescription dataset exists.</p>
      <button onClick={() => downloadJSON('hindi-handwriting-benchmark.json', res)}>Export results (JSON)</button>
    </section>
  </>;
}

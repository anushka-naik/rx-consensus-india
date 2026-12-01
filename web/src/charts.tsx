import { useState, type ReactNode } from 'react';

/** Small, dependency-free charts for the Analysis view. One hue carries
 *  magnitude; text stays in ink; every mark has a hover tooltip. */

interface Tip { x: number; y: number; content: ReactNode }
function useTip() {
  const [tip, setTip] = useState<Tip | null>(null);
  const node = tip && <div className="chart-tip" style={{ left: tip.x, top: tip.y }}>{tip.content}</div>;
  const on = (content: ReactNode) => ({
    onMouseMove: (e: React.MouseEvent) => {
      const box = (e.currentTarget.closest('.chart') as HTMLElement).getBoundingClientRect();
      setTip({ x: e.clientX - box.left + 12, y: e.clientY - box.top + 12, content });
    },
    onMouseLeave: () => setTip(null),
  });
  return { node, on };
}

const pct = (v: number | null | undefined) => v == null ? '—' : `${Math.round(v * 100)}%`;

export interface Bar { key: string; label: string; sub?: string; value: number | null; detail: ReactNode; strong?: boolean }

/** Horizontal bars on a shared 0–100% scale. */
export function BarChart({ bars, caption }: { bars: Bar[]; caption?: string }) {
  const { node, on } = useTip();
  return <div className="chart barchart" role="img" aria-label={caption}>
    {bars.map(b => <div key={b.key} className={`bar-row ${b.strong ? 'strong' : ''}`} {...on(b.detail)}>
      <span className="bar-label">{b.label}{b.sub && <small>{b.sub}</small>}</span>
      <span className="bar-track"><span className="bar-fill" style={{ width: `${(b.value ?? 0) * 100}%` }} /></span>
      <span className="bar-value">{pct(b.value)}</span>
    </div>)}
    <div className="bar-axis"><span /><span><i>0%</i><i>50%</i><i>100%</i></span><span /></div>
    {node}
  </div>;
}

/** Symmetric reader × reader matrix; sequential blue by agreement rate. */
export function Heatmap({ sources, label, rate, detail }: {
  sources: string[]; label: (id: string) => string;
  rate: (a: string, b: string) => number | null; detail: (a: string, b: string) => ReactNode;
}) {
  const { node, on } = useTip();
  return <div className="chart heatmap" style={{ gridTemplateColumns: `minmax(110px, auto) repeat(${sources.length}, minmax(52px, 1fr))` }}>
    <span />
    {sources.map(s => <span key={s} className="hm-col">{label(s)}</span>)}
    {sources.map(a => [
      <span key={`r-${a}`} className="hm-row">{label(a)}</span>,
      ...sources.map(b => {
        if (a === b) return <span key={b} className="hm-cell self">—</span>;
        const r = rate(a, b);
        return <span key={b} className={`hm-cell ${r != null && r > .55 ? 'dark' : ''}`} {...on(detail(a, b))}
          style={{ background: r == null ? 'var(--sunken)' : `color-mix(in oklab, var(--accent) ${Math.round(8 + r * 88)}%, white)` }}>
          {pct(r)}</span>;
      }),
    ])}
    {node}
  </div>;
}

/** Accuracy-vs-coverage over the acceptance threshold τ. Two series on one
 *  0–100% axis (same unit), legend plus direct end labels. */
export function CoverageCurve({ points, tau }: {
  points: { tau: number; coverage: number; accuracy: number | null; accepted: number; correct: number }[]; tau: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 560, H = 220, L = 40, R = 96, T = 12, B = 34;
  const x = (t: number) => L + t * (W - L - R), y = (v: number) => T + (1 - v) * (H - T - B);
  const line = (k: 'coverage' | 'accuracy') => points.filter(p => p[k] != null).map(p => `${x(p.tau)},${y(p[k] as number)}`).join(' ');
  const last = points[points.length - 1];
  const lastAcc = [...points].reverse().find(p => p.accuracy != null);
  const h = hover != null ? points[hover] : null;
  return <div className="chart curve">
    <div className="legend-row"><span><i className="swatch s0" />Fields auto-accepted (coverage)</span><span><i className="swatch s1" />Accuracy of accepted fields</span></div>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Coverage and accuracy of auto-accepted fields by threshold"
      onMouseMove={e => { const b = e.currentTarget.getBoundingClientRect(); const t = ((e.clientX - b.left) / b.width * W - L) / (W - L - R); setHover(Math.max(0, Math.min(points.length - 1, Math.round(t * (points.length - 1))))); }}
      onMouseLeave={() => setHover(null)}>
      {[0, .5, 1].map(v => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 6} y={y(v) + 4} className="tick" textAnchor="end">{v * 100}%</text></g>)}
      {[0, .5, 1].map(v => <text key={v} x={x(v)} y={H - 12} className="tick" textAnchor="middle">{v.toFixed(1)}</text>)}
      <text x={(L + W - R) / 2} y={H - 0} className="tick" textAnchor="middle">threshold τ (score = 1 − H)</text>
      <line x1={x(tau)} x2={x(tau)} y1={T} y2={H - B} className="tau" />
      <polyline points={line('coverage')} className="s0" />
      <polyline points={line('accuracy')} className="s1" />
      <text x={x(last.tau) + 6} y={y(last.coverage) + 4} className="end">coverage {pct(last.coverage)}</text>
      {lastAcc && <text x={x(lastAcc.tau) + 6} y={y(lastAcc.accuracy!) + (lastAcc.accuracy! > .9 ? 14 : -6)} className="end">accuracy {pct(lastAcc.accuracy)}</text>}
      {h && <g><line x1={x(h.tau)} x2={x(h.tau)} y1={T} y2={H - B} className="cross" />
        <circle cx={x(h.tau)} cy={y(h.coverage)} r="4.5" className="dot0" />
        {h.accuracy != null && <circle cx={x(h.tau)} cy={y(h.accuracy)} r="4.5" className="dot1" />}</g>}
    </svg>
    {h && <div className="chart-tip fixed"><b>τ = {h.tau.toFixed(2)}</b><br />{h.accepted} fields accepted ({pct(h.coverage)})<br />{h.correct} of them correct ({pct(h.accuracy)})</div>}
  </div>;
}

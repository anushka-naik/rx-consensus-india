import { useEffect, useState } from 'react';

export type DemoTab = 'setup' | 'readings' | 'consensus' | 'analysis' | 'experiments' | 'lines';
export interface DemoStep {
  id: string; target: string;
  /** Workspace the target lives in; omit for header controls visible on every tab. */
  tab?: DemoTab;
  title: string; doThis: string; say: string;
  done: boolean; optional?: boolean;
}
const TAB_LABEL: Record<DemoTab, string> = { setup: 'Setup', readings: 'Readings', consensus: 'Consensus', analysis: 'Analysis', experiments: 'Experiments', lines: 'Line reading' };

/** Puts a pulsing numbered label on the element with `data-demo={target}`. Attributes are set
 *  directly on the DOM node so React re-renders of className don't wipe the highlight. */
function useSpotlight(target: string | null, label: string, onSide: (side: 'left' | 'right') => void) {
  useEffect(() => {
    if (!target) return;
    let el: HTMLElement | null = null;
    const attach = () => {
      const next = document.querySelector<HTMLElement>(`[data-demo="${target}"]`);
      if (next === el) return;
      el?.removeAttribute('data-demo-label');
      el = next;
      if (el) {
        el.setAttribute('data-demo-label', label); el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        // Dock the guide on the opposite side of the screen so it never covers its own target.
        const rect = el.getBoundingClientRect();
        onSide(rect.left + rect.width / 2 < window.innerWidth / 2 && rect.width < window.innerWidth * .6 ? 'right' : 'left');
      }
    };
    attach();
    // Targets mount late (after a run, after switching tabs), so keep looking.
    const timer = setInterval(attach, 400);
    return () => { clearInterval(timer); el?.removeAttribute('data-demo-label'); };
  }, [target, label, onSide]);
}

export function DemoGuide({ steps, tab, onClose }: { steps: DemoStep[]; tab: DemoTab; onClose: () => void }) {
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [collapsed, setCollapsed] = useState(false);
  const [side, setSide] = useState<'left' | 'right'>('left');
  const complete = (s: DemoStep) => s.done || skipped.has(s.id);
  const index = steps.findIndex(s => !complete(s));
  const current = index >= 0 ? steps[index] : null;
  const onTab = !current?.tab || current.tab === tab;
  const target = current ? (onTab ? current.target : `tab-${current.tab}`) : null;
  const label = current ? `Step ${index + 1} · ${onTab ? current.title : `open ${TAB_LABEL[current.tab!]}`}` : '';
  useSpotlight(target, label, setSide);
  const finished = steps.filter(complete).length;

  return <aside className={`demo-guide ${side} ${collapsed ? 'collapsed' : ''}`} aria-label="Guided demo">
    <div className="demo-guide-head">
      <button className="demo-guide-title" onClick={() => setCollapsed(c => !c)} aria-expanded={!collapsed}>
        <span className="demo-dot" />Guided demo<b>{finished}/{steps.length}</b>
      </button>
      <button className="demo-close" onClick={onClose} aria-label="Exit guided demo">×</button>
    </div>
    <div className="demo-progress"><span style={{ width: `${finished / steps.length * 100}%` }} /></div>
    {!collapsed && <ol className="demo-steps">
      {finished > 0 && current && <li className="done demo-done-summary"><div className="demo-step-row"><span className="demo-num">✓</span><span>{finished} step{finished === 1 ? '' : 's'} done</span></div></li>}
      {steps.map((s, i) => {
        const isCurrent = s === current;
        // Finished steps fold into the summary row so the panel stays short and doesn't cover targets.
        if (current && complete(s)) return null;
        return <li key={s.id} className={complete(s) ? 'done' : isCurrent ? 'current' : ''}>
          <div className="demo-step-row"><span className="demo-num">{complete(s) ? '✓' : i + 1}</span><span>{s.title}{s.optional && <em> · optional</em>}</span></div>
          {isCurrent && <div className="demo-step-body">
            {!onTab && s.tab && <p className="demo-goto">First, open the <b>{TAB_LABEL[s.tab]}</b> tab (highlighted).</p>}
            <p><b>Do:</b> {s.doThis}</p>
            <p className="demo-say"><b>Say:</b> {s.say}</p>
            <button onClick={() => setSkipped(prev => new Set(prev).add(s.id))}>Skip step</button>
          </div>}
        </li>;
      })}
    </ol>}
    {!collapsed && !current && <div className="demo-step-body demo-finished">
      <p><b>That's the full tour.</b> Point out that agreement is a hypothesis to test, not a correctness guarantee. Ground-truth labels are the next step.</p>
    </div>}
  </aside>;
}

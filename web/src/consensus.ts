import type { AgreementRow } from './api';

/**
 * Client-side view of the agreement vote (src/pipeline/agreement.py).
 *
 * The UI does not decide anything here. It re-derives the numbers the
 * backend reported from the vote itself, so a reader can check them:
 * support, the agreement level and the normalized vote entropy.
 */

export const FUZZY_THRESHOLD = 85;

export interface VoteCluster { key: string; value: string; sources: string[] }
export interface Vote {
  clusters: VoteCluster[];
  absent: string[];
  /** True when the clusters came from an older cached result and were
   *  rebuilt here instead of reported by the pipeline. */
  reconstructed: boolean;
}

const norm = (s: string) => s.toLocaleLowerCase().replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim();
const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

export function voteOf(row: AgreementRow): Vote {
  const sources = Object.keys(row.values);
  if (row.clusters && row.absent) {
    const clusters = [...row.clusters]
      .sort((a, b) => b.sources.length - a.sources.length)
      .map((c, i) => ({ key: LETTERS[i] ?? String(i + 1), value: c.value, sources: c.sources }));
    return { clusters, absent: row.absent, reconstructed: false };
  }
  const absent = sources.filter(s => row.values[s] === null);
  const groups: { value: string; sources: string[] }[] = [];
  const winners = sources.filter(s => row.in_consensus[s]);
  if (winners.length) groups.push({ value: row.consensus ?? row.values[winners[0]] ?? '', sources: winners });
  for (const s of sources) {
    const v = row.values[s];
    if (v === null || winners.includes(s)) continue;
    // Never fold a dissenting reading into the consensus cluster.
    const g = groups.find((x, i) => !(i === 0 && winners.length) && norm(x.value) === norm(v));
    if (g) g.sources.push(s); else groups.push({ value: v, sources: [s] });
  }
  groups.sort((a, b) => b.sources.length - a.sources.length);
  return { clusters: groups.map((g, i) => ({ key: LETTERS[i] ?? String(i + 1), ...g })), absent, reconstructed: true };
}

/** Normalized vote entropy: H = −Σ pᵢ ln pᵢ / ln n, over clusters and "absent". */
export function entropy(counts: number[], n: number): number {
  if (n <= 1) return 0;
  const h = -counts.filter(c => c > 0).reduce((sum, c) => sum + (c / n) * Math.log(c / n), 0);
  return Math.abs(h / Math.log(n));
}

export interface Derivation {
  n: number;
  counts: { label: string; count: number }[];
  support: number;
  level: AgreementRow['level'];
  entropy: number;
  score: number;
  /** Whether each re-derived number equals what the pipeline reported. */
  checks: { support: boolean; level: boolean; entropy: boolean };
}

export function derive(row: AgreementRow, vote = voteOf(row)): Derivation {
  const n = row.n;
  const counts = [
    ...vote.clusters.map(c => ({ label: c.key, count: c.sources.length })),
    ...(vote.absent.length ? [{ label: '∅', count: vote.absent.length }] : []),
  ];
  const support = Math.max(0, ...vote.clusters.map(c => c.sources.length));
  const level: AgreementRow['level'] = support === n ? 'agree' : support > n / 2 ? 'majority' : 'conflict';
  const h = entropy(counts.map(c => c.count), n);
  return {
    n, counts, support, level, entropy: h, score: 1 - h,
    checks: {
      support: support === row.support,
      level: level === row.level,
      entropy: Math.abs(Math.round(h * 1000) / 1000 - row.entropy) < 0.0015,
    },
  };
}

export const verified = (d: Derivation) => d.checks.support && d.checks.level && d.checks.entropy;

/** "(2/3)·ln(2/3) + (1/3)·ln(1/3)" — the entropy sum, with the real counts. */
export function entropyTerms(d: Derivation): string {
  return d.counts.map(c => `(${c.count}/${d.n})·ln(${c.count}/${d.n})`).join(' + ');
}

export const LEVEL_LABEL: Record<AgreementRow['level'], string> = {
  agree: 'Unanimous', majority: 'Majority', conflict: 'Conflict',
};

// ---------------------------------------------------------------------------
// Field names, for people: "medications[Thyroxine].dose" → Medications · Thyroxine · Dose

export interface FieldName { section: string; item: string | null; label: string; indent: boolean }

const SCALAR: Record<string, [string, string]> = {
  'patient.name': ['Patient', 'Name'],
  'patient.age': ['Patient', 'Age'],
  'vitals.bp': ['Vitals', 'Blood pressure'],
  'vitals.pulse': ['Vitals', 'Pulse'],
};
const LISTS: Record<string, string> = {
  conditions: 'Conditions', medications: 'Medications', 'vitals.other': 'Vitals', allergies: 'Allergies',
};

export function fieldName(field: string): FieldName {
  if (SCALAR[field]) { const [section, label] = SCALAR[field]; return { section, item: null, label, indent: false }; }
  const m = field.match(/^(.*?)\[(.*)\](?:\.(dose|frequency))?$/);
  if (m) {
    const [, list, item, attr] = m;
    const section = LISTS[list] ?? list;
    if (attr) return { section, item, label: attr === 'dose' ? 'Dose' : 'Frequency', indent: true };
    return { section, item, label: item, indent: false };
  }
  const parts = field.split('.');
  return { section: parts.length > 1 ? parts[0] : 'Fields', item: null, label: parts[parts.length - 1], indent: false };
}

export function fieldTitle(field: string): string {
  const f = fieldName(field);
  return [f.section, f.indent ? f.item : null, f.label].filter(Boolean).join(' · ');
}

/** Flattens extracted fields into (path, value) rows for a readable table. */
export function flattenFields(value: unknown, path = ''): { path: string; value: string | null }[] {
  if (value === null || value === undefined) return path ? [{ path, value: null }] : [];
  if (Array.isArray(value)) {
    if (!value.length) return path ? [{ path, value: null }] : [];
    return value.flatMap((v, i) => flattenFields(v, `${path}[${i + 1}]`));
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) => flattenFields(v, path ? `${path}.${k}` : k));
  }
  const text = String(value).trim();
  return [{ path, value: text || null }];
}

/** Points for the coverage/accuracy curve over the acceptance threshold τ. */
export function curvePoints(rows: { score: number; correct: boolean | null; consensus?: string | null }[]) {
  const total = rows.length;
  return Array.from({ length: 21 }, (_, i) => {
    const tau = i / 20;
    const accepted = rows.filter(r => r.correct !== null && r.score >= tau - 1e-9);
    const correct = accepted.filter(r => r.correct).length;
    return { tau, coverage: total ? accepted.length / total : 0, accuracy: accepted.length ? correct / accepted.length : null, accepted: accepted.length, correct };
  });
}

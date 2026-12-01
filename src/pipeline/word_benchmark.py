"""Scoring for word-level handwriting benchmarks (e.g. IIIT-INDIC-HW-WORDS Hindi).

Each sample is one cropped handwritten word with a human transcription. Every
reader returns raw text; this module normalizes it, scores each reader, votes
across readers with the same rule the app uses for prescription fields, and
summarizes everything with bootstrap confidence intervals.

Rules, fixed before any test result was seen:

* Normalization (applied identically to predictions and labels): Unicode NFC,
  drop zero-width joiners, keep only Devanagari letters, signs and digits,
  remove all whitespace. A word-crop has one word, so pieces a detector split
  apart are joined. Output with no Devanagari left counts as "no answer".
* Vote: readers that give the same normalized string form one cluster; each
  reader has one vote of weight 1 and a reader with no answer votes "absent".
  support = size of the largest cluster, n = number of readers.
  agree: support == n; majority: support > n/2; otherwise conflict.
  The strict rule accepts the majority value only (support > n/2), the same
  rule as src/pipeline/agreement.py. The lenient "present-only" rule accepts a
  value that at least two readers give and more than half of the readers that
  answered give.
* Score = 1 - normalized vote entropy over clusters and "absent".
* Intervals: 95% Wilson score intervals for proportions (accuracies), 95%
  percentile bootstrap for mean CER.
"""

from __future__ import annotations

import math
import random
import re
import unicodedata
from collections import Counter

_ZERO_WIDTH = re.compile("[​‌‍﻿]")
# Devanagari block (letters, matras, virama, nukta, digits) plus the Vedic /
# extended block; danda (U+0964/0965) is punctuation and is dropped.
_NOT_DEVANAGARI = re.compile("[^ऀ-ॣ०-ॿ꣠-ꣿ]")


def normalize(text: str | None) -> str | None:
    if not text:
        return None
    text = unicodedata.normalize("NFC", text)
    text = _ZERO_WIDTH.sub("", text)
    text = _NOT_DEVANAGARI.sub("", text)
    return text or None


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance over Unicode code points."""
    if a == b:
        return 0
    if not a or not b:
        return len(a) or len(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(pred: str | None, truth: str) -> float:
    """Character error rate of one prediction; no answer counts as deleting
    every character (CER 1.0)."""
    return edit_distance(pred or "", truth) / max(1, len(truth))


def vote(preds: dict[str, str | None]) -> dict:
    n = len(preds)
    groups: dict[str, list[str]] = {}
    absent = []
    for src, p in preds.items():
        if p is None:
            absent.append(src)
        else:
            groups.setdefault(p, []).append(src)
    clusters = sorted(({"value": v, "sources": s} for v, s in groups.items()),
                      key=lambda c: (-len(c["sources"]), c["value"]))
    support = len(clusters[0]["sources"]) if clusters else 0
    level = "agree" if support == n else "majority" if support > n / 2 else "conflict"
    counts = [len(c["sources"]) for c in clusters] + ([len(absent)] if absent else [])
    h = -sum(c / n * math.log(c / n) for c in counts if c) / math.log(n) if n > 1 else 0.0
    top = clusters[0] if clusters else None
    answered = n - len(absent)
    strict = top["value"] if top and support > n / 2 else None
    lenient = top["value"] if top and support >= 2 and support > answered / 2 else None
    # A tie for the top cluster is never a majority (support > n/2 excludes it),
    # but the lenient rule must not pick one of two tied values arbitrarily.
    if lenient and len(clusters) > 1 and len(clusters[1]["sources"]) == support:
        lenient = None
    return {"clusters": clusters, "absent": absent, "support": support, "n": n, "level": level,
            "score": round(1 - abs(h), 4), "consensus": strict, "present_consensus": lenient}


def _ci(values: list[float], rng: random.Random, reps: int = 2000) -> list[float] | None:
    """Percentile bootstrap 95% CI of the mean."""
    if not values:
        return None
    k = len(values)
    means = sorted(sum(values[rng.randrange(k)] for _ in range(k)) / k for _ in range(reps))
    return [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)]


def wilson(k: int, n: int, z: float = 1.959964) -> list[float] | None:
    """95% Wilson score interval for a proportion; sensible at 0/n and n/n,
    where a bootstrap interval collapses to a single point."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from discordant pair counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 6)


def score_items(items: list[dict], readers: list[str], best_reader: str | None = None,
                seed: int = 13) -> dict:
    """items: [{"id", "truth", "preds": {reader: raw text}, "seconds": {reader: s}}].

    best_reader is the single reader chosen on the dev split; it is used for
    the fallback combination and the significance test. Choosing it on the
    test split would be best-in-hindsight, so the caller passes it in."""
    rng = random.Random(seed)
    rows = []
    for it in items:
        truth = normalize(it["truth"]) or ""
        preds = {r: normalize(it["preds"].get(r)) for r in readers}
        v = vote(preds)
        rows.append({
            "id": it["id"], "truth": truth, "preds": preds, "vote": v,
            "correct": {r: preds[r] == truth for r in readers},
            "cer": {r: cer(preds[r], truth) for r in readers},
            "consensus_correct": None if v["consensus"] is None else v["consensus"] == truth,
            "present_correct": None if v["present_consensus"] is None else v["present_consensus"] == truth,
            "seconds": it.get("seconds", {}),
        })
    n = len(rows)

    def rate(flags: list[bool]) -> dict:
        vals = [1.0 if f else 0.0 for f in flags]
        k = int(sum(vals))
        return {"k": k, "n": len(vals),
                "rate": round(k / len(vals), 4) if vals else None, "ci": wilson(k, len(vals))}

    reader_stats = {}
    for r in readers:
        secs = [row["seconds"][r] for row in rows if r in row["seconds"]]
        cers = [row["cer"][r] for row in rows]
        reader_stats[r] = {
            "word_accuracy": rate([row["correct"][r] for row in rows]),
            "cer": {"mean": round(sum(cers) / n, 4) if n else None, "ci": _ci(cers, rng)},
            "answered": sum(row["preds"][r] is not None for row in rows),
            "median_seconds": round(sorted(secs)[len(secs) // 2], 3) if secs else None,
        }

    def selective(key: str) -> dict:
        decided = [row[key] for row in rows if row[key] is not None]
        return {"coverage": round(len(decided) / n, 4) if n else None,
                "accepted": len(decided),
                "selective_accuracy": rate(decided),
                "accuracy_over_all": rate([row[key] is True for row in rows])}

    by_level = {}
    for lvl in ("agree", "majority", "conflict"):
        sub = [row for row in rows if row["vote"]["level"] == lvl]
        decided = [row["consensus_correct"] for row in sub if row["consensus_correct"] is not None]
        by_level[lvl] = {"items": len(sub), "decided": len(decided), "correct": sum(decided)}

    combo = None
    if best_reader:
        # Consensus where readers agree; otherwise the dev-chosen best reader,
        # flagged for review. Full coverage, so it compares 1:1 with that reader.
        combo_ok = [row["consensus_correct"] if row["consensus_correct"] is not None
                    else row["correct"][best_reader] for row in rows]
        best_ok = [row["correct"][best_reader] for row in rows]
        b = sum(1 for x, y in zip(combo_ok, best_ok) if x and not y)
        c = sum(1 for x, y in zip(combo_ok, best_ok) if y and not x)
        combo = {"reader": best_reader, "word_accuracy": rate(combo_ok),
                 "flagged_for_review": sum(row["consensus_correct"] is None for row in rows),
                 "mcnemar": {"combo_only": b, "reader_only": c, "p": mcnemar_exact(b, c)}}

    oracle = rate([any(row["correct"].values()) for row in rows])
    curve = []
    for i in range(21):
        tau = i / 20
        acc = [row for row in rows if row["consensus_correct"] is not None and row["vote"]["score"] >= tau - 1e-9]
        ok = sum(row["consensus_correct"] for row in acc)
        curve.append({"tau": tau, "coverage": round(len(acc) / n, 4) if n else 0, "accepted": len(acc),
                      "correct": ok, "accuracy": round(ok / len(acc), 4) if acc else None})

    pairs = []
    for i, a in enumerate(readers):
        for bb in readers[i + 1:]:
            compared = [row for row in rows if row["preds"][a] is not None or row["preds"][bb] is not None]
            agree = sum(row["preds"][a] == row["preds"][bb] for row in compared)
            pairs.append({"a": a, "b": bb, "compared": len(compared), "agree": agree,
                          "rate": round(agree / len(compared), 4) if compared else None})

    cer_bins = Counter()
    for row in rows:
        for r in readers:
            c = row["cer"][r]
            cer_bins[(r, "0" if c == 0 else "≤0.25" if c <= .25 else "≤0.5" if c <= .5 else ">0.5")] += 1

    return {
        "n": n, "readers": reader_stats,
        "consensus": selective("consensus_correct"),
        "present_consensus": selective("present_correct"),
        "fallback": combo, "oracle_any_reader": oracle, "by_level": by_level,
        "curve": curve, "pairwise": pairs,
        "cer_bins": {r: {b: cer_bins[(r, b)] for b in ("0", "≤0.25", "≤0.5", ">0.5")} for r in readers},
        "examples": [{"id": row["id"], "truth": row["truth"], "preds": row["preds"],
                      "level": row["vote"]["level"], "consensus": row["vote"]["consensus"],
                      "consensus_correct": row["consensus_correct"]} for row in rows],
    }

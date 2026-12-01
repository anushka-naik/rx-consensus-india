"""Corpus-level analysis: reader-vs-reader agreement and accuracy against
answer keys, aggregated over every demo sample that has one.

Everything is recomputed from cached reader outputs with the same agreement
function a live run uses (api.blocks._agreement), so the benchmark and the
per-run view can never disagree. Nothing is estimated: a sample whose readings
are not all cached is reported as incomplete and left out of the totals.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from api import cache as cache_mod
from api.blocks import SOURCES, _agreement
from api.cache import BlockCache, image_key
from pipeline.agreement import compare_extractions
from pipeline.evaluation import evaluate
from pipeline.output_templates import DEFAULT_TEMPLATE, output_cache_key


def _cluster_of(row: dict, src: str):
    for i, cluster in enumerate(row.get("clusters") or []):
        if src in cluster["sources"]:
            return i
    return None


def pairwise_agreement(rows: list[dict], sources: list[str]) -> dict:
    """For each pair of readers: of the fields where at least one of them
    gave a value (and both were asked), how often they gave the same one.
    Positive agreement, so two readers that both found nothing do not
    inflate each other's score."""
    pairs = []
    for a, b in combinations(sources, 2):
        compared = agree = 0
        for row in rows:
            if a not in row["values"] or b not in row["values"]:
                continue
            ca, cb = _cluster_of(row, a), _cluster_of(row, b)
            if ca is None and cb is None:
                continue
            compared += 1
            agree += ca is not None and ca == cb
        pairs.append({"a": a, "b": b, "compared": compared, "agree": agree,
                      "rate": round(agree / compared, 3) if compared else None})
    return {"sources": sources, "pairs": pairs}


def _sample_run(path: Path) -> tuple[dict, list[str]]:
    cache = BlockCache(cache_mod.DEFAULT_CACHE_DIR, image_key(path.read_bytes()),
                       read=True, replay_delay=0, variant=output_cache_key(True, DEFAULT_TEMPLATE))
    outputs, missing = {}, []
    for s in SOURCES:
        out = cache.load(s.translate_id)
        if out is None:
            missing.append(s.translate_id)
        else:
            outputs[s.translate_id] = out
    return outputs, missing


def run_benchmark(samples: dict[str, tuple[Path, dict]]) -> dict:
    readers: dict[str, dict] = {s.extract_id: {"correct": 0, "total": 0, "extra": 0, "wrong": 0, "missed": 0} for s in SOURCES}
    consensus = {"correct": 0, "total": 0, "extra": 0, "wrong": 0, "missed": 0}
    lenient = dict(consensus)
    by_level = {lvl: {"fields": 0, "decided": 0, "correct": 0} for lvl in ("agree", "majority", "conflict")}
    pair_totals: dict[tuple[str, str], list[int]] = {}
    per_sample, judged_rows, incomplete = [], [], {}

    for name, (path, truth) in samples.items():
        outputs, missing = _sample_run(path)
        if missing:
            incomplete[name] = missing
            continue
        agreement = _agreement({"by_dep": outputs}, compare_extractions)
        by_extractor = {s.extract_id: outputs[s.translate_id] for s in SOURCES}
        records = {src: out.get("fields") for src, out in by_extractor.items()}
        result = evaluate(records, agreement["rows"], truth)

        for src, score in result["readers"].items():
            for k in readers[src]:
                readers[src][k] += score[k]
        for k in consensus:
            consensus[k] += result["consensus"][k]
            lenient[k] += result["present_consensus"][k]
        for lvl, v in result["by_level"].items():
            for k in v:
                by_level[lvl][k] += v[k]
        for p in pairwise_agreement(agreement["rows"], list(records))["pairs"]:
            t = pair_totals.setdefault((p["a"], p["b"]), [0, 0])
            t[0] += p["compared"]; t[1] += p["agree"]
        judged_rows.extend({"sample": name, "field": j["field"], "level": j["level"],
                            "score": round(1 - j["entropy"], 3), "correct": j["correct"]}
                           for j in result["rows"])
        per_sample.append({
            "name": name,
            "scenario": truth.get("scenario"),
            "summary": agreement["summary"],
            "consensus": {k: result["consensus"][k] for k in ("correct", "total", "extra", "accuracy")},
            "readers": {src: {k: s[k] for k in ("correct", "total", "extra", "accuracy")}
                        for src, s in result["readers"].items()},
        })

    def rate(d):
        return {**d, "accuracy": round(d["correct"] / d["total"], 3) if d["total"] else None}

    return {
        "samples": per_sample,
        "incomplete": incomplete,
        "readers": {src: rate(v) for src, v in readers.items()},
        "consensus": rate(consensus),
        "present_consensus": rate(lenient),
        "by_level": by_level,
        "pairwise": {"sources": [s.extract_id for s in SOURCES],
                     "pairs": [{"a": a, "b": b, "compared": c, "agree": g,
                                "rate": round(g / c, 3) if c else None}
                               for (a, b), (c, g) in pair_totals.items()]},
        "rows": judged_rows,
    }

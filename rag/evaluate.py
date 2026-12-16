"""Offline, single-relevant-document evaluation of the fixed simulated store."""

import argparse
import json
from hashlib import sha256

import numpy as np

from .model_files import ROOT
from .search import EMBEDDING, THRESHOLD, Index, chunk, load


def metrics(rows: list[dict]) -> dict:
    positive = [r for r in rows if r["expected"]]
    negative = [r for r in rows if not r["expected"]]
    answered = [r for r in rows if r["citation"]]

    def fraction(count: float, total: int) -> float | None:
        return round(count / total, 5) if total else None

    hits = sum(bool(r["rank"]) for r in positive)
    return {
        "questions": len(rows),
        "answerable": len(positive),
        "unanswerable": len(negative),
        "drafts": len(answered),
        "recall_at_1": fraction(sum(r["rank"] == 1 for r in positive), len(positive)),
        "recall_at_3": fraction(hits, len(positive)),
        "precision_at_3": fraction(hits, 3 * len(positive)),
        "mrr_at_3": fraction(
            sum(1 / r["rank"] for r in positive if r["rank"]), len(positive)
        ),
        "answerable_correct": fraction(
            sum(r["correct"] for r in positive), len(positive)
        ),
        "correct_including_abstentions": fraction(
            sum(r["correct"] for r in rows), len(rows)
        ),
        "citation_accuracy": fraction(
            sum(r["citation"] == r["expected"] for r in answered), len(answered)
        ),
        "exact_quote_faithfulness": fraction(
            sum(r["quoted"] for r in answered), len(answered)
        ),
        "unanswerable_abstention": fraction(
            sum(r["citation"] is None for r in negative), len(negative)
        ),
        "latency_ms_p50_p95": np.percentile([r["latency_ms"] for r in rows], [50, 95])
        .round(2)
        .tolist(),
    }


def run(split: str) -> dict:
    policies = (ROOT / "policies.json").read_bytes()
    questions = (ROOT / (split + ".json")).read_bytes()
    passages = [
        p
        for i, d in enumerate(json.loads(policies), 1)
        for p in chunk(i, 1, d["title"], d["content"])
    ]
    corpus = {p.source: p.text for p in passages}
    pipe = load("local")
    index = Index(passages, pipe.build(passages))
    pipe.answer(index, "How can I track my package?")
    rows = []
    for q, doc, *reference in json.loads(questions):
        expected = f"D{doc}-v1-C1" if doc else None
        if doc and reference:
            assert reference[0] in corpus[expected]
        result = pipe.answer(index, q)
        ids = [h["source"] for h in result["hits"]]
        citation = result["citation"]
        draft = result["draft"]
        rows.append(
            {
                "question": q,
                "expected": expected,
                "citation": citation,
                "rank": ids.index(expected) + 1 if expected in ids else None,
                "top": [[h["source"], h["score"]] for h in result["hits"]],
                "reason": result["reason"],
                "correct": citation == expected
                and (not doc or not reference or reference[0] in draft),
                "quoted": bool(
                    citation and citation in ids and draft == corpus[citation]
                ),
                "latency_ms": result["latency_ms"],
            }
        )
    return {
        "corpus_sha256": sha256(policies).hexdigest(),
        "questions_sha256": sha256(questions).hexdigest(),
        "split": split,
        "encoder": EMBEDDING,
        "generator": pipe.select.name,
        "threshold": THRESHOLD,
        "metrics": metrics(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["validation", "holdout"])
    args = parser.parse_args()
    print(json.dumps(run(args.split), indent=2))

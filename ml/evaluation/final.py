"""Freeze validation decisions before a single final comparison."""

import argparse
import csv
import json
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import torch
from scipy.optimize import minimize_scalar
from scipy.special import log_softmax, softmax
from sklearn.model_selection import GroupShuffleSplit

from ml.evaluation.baselines import metrics
from ml.reports import REPORTS
from ml.training.baselines import DATA, OUT, ROOT, SPLIT, digest, partition
from ml.training.neural import SOURCE, IntentLSTM, encode

FREEZE = ROOT / REPORTS / "selection.v1.json"
FINAL = ROOT / REPORTS / "holdout.v1.json"
PROBES = [
    "Write a sonnet about trees",
    "What is the capital of Japan?",
    "Solve 3x plus 4 equals ten",
    "How do I bake bread?",
    "Who won the World Cup?",
]
MODELS = ("lr", "svm", "lstm", "distilbert")


def temperature(scores: np.ndarray, y: np.ndarray) -> float:
    def objective(t: float) -> float:
        return float(-log_softmax(scores / t, axis=1)[np.arange(len(y)), y].mean())

    return float(minimize_scalar(objective, bounds=(0.01, 10), method="bounded").x)


def calibration(conf: np.ndarray, right: np.ndarray, threshold: float) -> dict:
    bins = []
    ece = 0.0
    for i in range(10):
        keep = np.minimum((conf * 10).astype(int), 9) == i
        if keep.any():
            acc = float(right[keep].mean())
            avg = float(conf[keep].mean())
            bins.append([i, int(keep.sum()), avg, acc])
            ece += float(keep.mean()) * abs(acc - avg)
    accepted = conf >= threshold
    return {
        "ece": ece,
        "bins": bins,
        "coverage": float(accepted.mean()),
        "accepted_error": float(1 - right[accepted].mean()) if accepted.any() else None,
    }


def cutoff(conf: np.ndarray, right: np.ndarray) -> float:
    for t in (0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999):
        keep = conf >= t
        if keep.sum() >= 100 and right[keep].mean() >= 0.995:
            return t
    return 1.01


def predictor(name: str) -> tuple[Callable, list[str], dict]:
    if name in ("lr", "svm"):
        meta = json.loads((OUT / "training.json").read_text())
        path = OUT / f"{name}.joblib"
        if (
            meta["split"] != SPLIT
            or digest(path) != meta[name]["sha256"]
            or meta["lock"] != digest(ROOT / "uv.lock")
        ):
            raise ValueError("Baseline mismatch")
        pipe = joblib.load(path)
        return (
            pipe.decision_function,
            pipe.classes_.tolist(),
            {"sha256": digest(path), "bytes": path.stat().st_size},
        )
    folder = ROOT / "artifacts/neural/v1/full" / name
    meta = json.loads((folder / "run.json").read_text())
    path = folder / "best.pt"
    if meta["split"] != SPLIT or digest(path) != meta["sha256"]:
        raise ValueError("Checkpoint mismatch")
    labels = meta["labels"]
    if name == "lstm":
        model = IntentLSTM(len(meta["vocab"]) + 2, len(labels))
    else:
        from transformers import (
            DistilBertConfig,
            DistilBertForSequenceClassification,
            DistilBertTokenizerFast,
        )

        tokenizer = DistilBertTokenizerFast.from_pretrained(
            SOURCE, local_files_only=True
        )
        model = DistilBertForSequenceClassification(
            DistilBertConfig.from_pretrained(SOURCE, num_labels=len(labels))
        )
    model.load_state_dict(torch.load(path, weights_only=True))
    model.eval()

    @torch.inference_mode()
    def predict(texts: list[str]) -> np.ndarray:
        if name == "lstm":
            return model(*encode(texts, meta["vocab"])).numpy()
        batch = tokenizer(
            texts, padding=True, truncation=True, max_length=48, return_tensors="pt"
        )
        return model(**batch).logits.numpy()

    return (
        predict,
        labels,
        {
            "sha256": digest(path),
            "bytes": path.stat().st_size,
            "history": meta["history"],
            "run": digest(folder / "run.json"),
        },
    )


def assess(
    name: str, x: list[str], y: list[str], groups: list[str], fixed: dict | None
) -> dict:
    predict, labels, info = predictor(name)
    if fixed and info != fixed["artifact"]:
        raise ValueError("Artifact changed after freeze")
    scores = np.vstack([predict(x[i : i + 64]) for i in range(0, len(x), 64)]).astype(
        float
    )
    target = np.array([labels.index(v) for v in y])
    choices = scores.argmax(1)
    right = choices == target
    result = metrics(y, [labels[i] for i in choices])
    if fixed:
        t = fixed["temperature"]
        threshold = fixed["threshold"]
        check = np.arange(len(y))
    else:
        fit, check = next(
            GroupShuffleSplit(n_splits=1, test_size=0.5, random_state=42).split(
                x, y, groups
            )
        )
        t = temperature(scores[fit], target[fit])
        threshold = cutoff(softmax(scores[check] / t, axis=1).max(1), right[check])
        probes = softmax(predict(PROBES) / t, axis=1).max(1)
        result["ood_accepted"] = int((probes >= threshold).sum())
        times = []
        for text in x[:100]:
            start = perf_counter()
            predict([text])
            times.append((perf_counter() - start) * 1000)
        result["latency_ms"] = np.percentile(times, [50, 95]).tolist()
        result.update(artifact=info, temperature=t, threshold=threshold)
    result["unscaled_ece"] = calibration(
        softmax(scores[check], axis=1).max(1), right[check], threshold
    )["ece"]
    result["calibrated"] = calibration(
        softmax(scores[check] / t, axis=1).max(1), right[check], threshold
    )
    print(name, result["report"]["macro avg"]["f1-score"], flush=True)
    return result


def main(final: bool) -> None:
    output = FINAL if final else FREEZE
    if output.exists() or FINAL.exists():
        raise FileExistsError("Version already evaluated")
    inputs = {
        "split": SPLIT,
        "data": DATA,
        "lock": digest(ROOT / "uv.lock"),
        "evaluation": digest(Path(__file__)),
        "tokenizer": {
            f: digest(SOURCE / f)
            for f in (
                "tokenizer.json",
                "tokenizer_config.json",
                "vocab.txt",
                "config.json",
            )
        },
        "code": {
            f: digest(ROOT / f)
            for f in (
                "scripts/prepare_bitext.py",
                "ml/training/neural.py",
                "ml/training/transfer.py",
                "ml/evaluation/baselines.py",
                "ml/training/baselines.py",
            )
        },
    }
    if final:
        frozen = json.loads(FREEZE.read_text())
        data = ROOT / "data/processed/bitext.v1.csv"
        if (
            frozen["inputs"] != inputs
            or digest(data) != DATA
            or digest(ROOT / "configs/splits.v1.json") != SPLIT
        ):
            raise ValueError("Input drift")
        for name in MODELS:
            _, _, artifact = predictor(name)
            if artifact != frozen["models"][name]["artifact"]:
                raise ValueError("Artifact drift")
        with data.open(encoding="utf8", newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if r["split"] == "test"]
        x, y, g = (
            [r["instruction"] for r in rows],
            [r["intent"] for r in rows],
            [r["group"] for r in rows],
        )
    else:
        x, y, g = partition("validation")
    results = {
        n: assess(n, x, y, g, frozen["models"][n] if final else None) for n in MODELS
    }
    winner = (
        frozen["selected"]
        if final
        else max(MODELS, key=lambda n: results[n]["report"]["macro avg"]["f1-score"])
    )
    report = {"selected": winner, "inputs": inputs, "models": results, "count": len(x)}
    if final:
        report["freeze"] = digest(FREEZE)
    with output.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true")
    main(parser.parse_args().final)

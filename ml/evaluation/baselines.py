"""Evaluate locally trained, trusted v1 pipelines on validation only."""

import json
from collections import Counter

import joblib
from sklearn.metrics import classification_report, confusion_matrix

from ml.reports import REPORTS
from ml.training.baselines import DATA, OUT, ROOT, SPLIT, digest, partition


def metrics(y: list[str], pred: list[str]) -> dict:
    labels = sorted(set(y) | set(pred))
    errors = Counter((a, b) for a, b in zip(y, pred, strict=True) if a != b)
    return {
        "labels": labels,
        "matrix": confusion_matrix(y, pred, labels=labels).tolist(),
        "report": classification_report(y, pred, output_dict=True, zero_division=0),
        "errors": sum(errors.values()),
        "top_errors": errors.most_common(10),
    }


def main() -> None:
    x, y, _ = partition("validation")
    meta = json.loads((OUT / "training.json").read_text())
    if (meta["data"], meta["split"], meta["lock"]) != (
        DATA,
        SPLIT,
        digest(ROOT / "uv.lock"),
    ):
        raise ValueError("Training provenance mismatch")
    for name in ("lr", "svm"):
        path = OUT / f"{name}.joblib"
        if digest(path) != meta[name]["sha256"]:
            raise ValueError("Artifact digest mismatch")
        result = metrics(y, joblib.load(path).predict(x).tolist())
        meta[name]["validation"] = result
        print(
            name,
            result["errors"],
            result["report"]["accuracy"],
            result["report"]["macro avg"],
            result["report"]["weighted avg"],
            result["top_errors"][:4],
        )
    (ROOT / REPORTS / "baselines.v1.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()

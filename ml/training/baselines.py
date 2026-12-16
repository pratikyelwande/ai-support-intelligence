"""Fit v1 intent baselines on the frozen Phase 2 training partition."""

import csv
import hashlib
import json
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/baselines/v1"
SEED = 42
SPLIT = "0931f06661c8f6d490d9a4f26a9f09afcabfbcf27e17da21bbbe0b70033c998c"
DATA = "dacbeb1077cbb2b29b94b7226640239d12605b16817acd14620f8abc75b7e654"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def partition(name: str) -> tuple[list[str], list[str], list[str]]:
    if name not in {"train", "validation"}:
        raise ValueError("Reserved partition")
    data = ROOT / "data/processed/bitext.v1.csv"
    if digest(ROOT / "configs/splits.v1.json") != SPLIT or digest(data) != DATA:
        raise ValueError("Unexpected Phase 2 inputs")
    with data.open(encoding="utf8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == name]
    return (
        [r["instruction"] for r in rows],
        [r["intent"] for r in rows],
        [r["group"] for r in rows],
    )


def search(name: str) -> GridSearchCV:
    classifier = {
        "lr": LogisticRegression(solver="saga", random_state=SEED, max_iter=500),
        "svm": LinearSVC(random_state=SEED, max_iter=5000),
    }[name]
    pipe = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("model", classifier),
        ]
    )
    return GridSearchCV(
        pipe,
        {"model__C": [1, 4]},
        scoring="f1_macro",
        cv=StratifiedGroupKFold(3, shuffle=True, random_state=SEED),
        error_score="raise",
    )


def main() -> None:
    x, y, g = partition("train")
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {
        "seed": SEED,
        "split": SPLIT,
        "data": DATA,
        "lock": digest(ROOT / "uv.lock"),
    }
    for name in ("svm", "lr"):
        fit = search(name).fit(x, y, groups=g)
        path = OUT / f"{name}.joblib"
        joblib.dump(fit.best_estimator_, path)
        meta[name] = {
            "sha256": digest(path),
            "bytes": path.stat().st_size,
            "best": fit.best_params_,
            "cv": dict(
                zip(
                    map(str, fit.cv_results_["params"]),
                    fit.cv_results_["mean_test_score"],
                    strict=True,
                )
            ),
        }
        print(name, meta[name], flush=True)
    (OUT / "training.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()

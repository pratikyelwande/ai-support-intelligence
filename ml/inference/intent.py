"""Offline-only loading of the local, hash-pinned Phase 4 classifier."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ml.reports import LOCAL, REPORTS

ROOT = Path(__file__).resolve().parents[2]
VERSION = "distilbert-local-v1" if LOCAL else "distilbert-v1"


@dataclass(frozen=True)
class Result:
    intent: str
    confidence: float
    truncated: bool = False


class Predictor(Protocol):
    def __call__(self, text: str) -> Result: ...


def verify(path: Path, expected: str) -> None:
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Inference artifact digest mismatch")


def load_model(root: Path = ROOT) -> Predictor:
    selection = json.loads((root / REPORTS / "selection.v1.json").read_text())
    if selection["selected"] != "distilbert":
        raise ValueError("Unexpected model")
    spec = selection["models"]["distilbert"]
    checkpoint = root / "artifacts/neural/v1/full/distilbert/best.pt"
    directory = root / ".cache/distil"
    verify(checkpoint, spec["artifact"]["sha256"])
    for name, sha in selection["inputs"]["tokenizer"].items():
        verify(directory / name, sha)

    import torch
    from transformers import (
        DistilBertConfig,
        DistilBertForSequenceClassification,
        DistilBertTokenizerFast,
    )

    labels = spec["labels"]
    config = DistilBertConfig.from_json_file(str(directory / "config.json"))
    config.num_labels = len(labels)
    tokenizer = DistilBertTokenizerFast(
        tokenizer_file=str(directory / "tokenizer.json")
    )
    model = DistilBertForSequenceClassification(config)
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    model.eval()

    @torch.inference_mode()
    def predict(text: str) -> Result:
        batch = tokenizer(text, truncation=True, max_length=48, return_tensors="pt")
        truncated = bool(batch.encodings[0].overflowing)
        logits = model(**batch).logits[0]
        scores = torch.softmax(logits.double() / spec["temperature"], dim=0)
        prob, index = scores.max(dim=0)
        return Result(labels[index.item()], prob.item(), truncated)

    predict("check delivery")
    return predict

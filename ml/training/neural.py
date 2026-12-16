"""CPU training for Phase 4. Default to a balanced smoke experiment."""

import argparse
import json
import random

import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from ml.training.baselines import ROOT, SEED, SPLIT, digest, partition
from ml.training.transfer import classify
from ml.training.transfer import prefix as frozen_prefix
from scripts.prepare_bitext import tokens

SOURCE = ROOT / ".cache/distil"
SHA = "5e3f1108e3cb34ee048634875d8482665b65ac713291a7e32396fb18f6ff0063"


class IntentLSTM(nn.Module):
    def __init__(self, size: int, classes: int):
        super().__init__()
        self.embedding = nn.Embedding(size, 64, padding_idx=0)
        self.encoder = nn.LSTM(64, 96, batch_first=True)
        self.head = nn.Sequential(nn.Dropout(0.25), nn.Linear(96, classes))

    def forward(self, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        sequence, _ = self.encoder(self.embedding(ids))
        return self.head(sequence[torch.arange(len(ids)), mask.sum(1) - 1])


def encode(
    texts: list[str], vocab: dict[str, int]
) -> tuple[torch.Tensor, torch.Tensor]:
    ids = nn.utils.rnn.pad_sequence(
        [torch.tensor([vocab.get(w, 1) for w in tokens(t)[:48]] or [1]) for t in texts],
        batch_first=True,
    )
    return ids, ids.ne(0)


def sample(part: str, limit: int) -> tuple[list[str], list[str]]:
    x, y, _ = partition(part)
    if not limit:
        return x, y
    rng = random.Random(SEED)
    idx = [
        i
        for label in sorted(set(y))
        for i in rng.sample([j for j, v in enumerate(y) if v == label], limit)
    ]
    return [x[i] for i in idx], [y[i] for i in idx]


def run(kind: str, full: bool) -> None:
    torch.manual_seed(SEED)
    train, labels = sample("train", 0 if full else 4)
    val, truth = sample("validation", 0 if full else 2)
    classes = sorted(set(labels))
    out = ROOT / "artifacts/neural/v1" / ("full" if full else "smoke") / kind
    out.mkdir(parents=True, exist_ok=True)
    vocab = {}
    if kind == "lstm":
        vocab = {
            w: i for i, w in enumerate(sorted({w for t in train for w in tokens(t)}), 2)
        }
        model = IntentLSTM(len(vocab) + 2, len(classes))
        lr = 0.003
    else:
        from transformers import (
            DistilBertForSequenceClassification,
            DistilBertTokenizerFast,
        )

        if digest(SOURCE / "model.safetensors") != SHA:
            raise ValueError("Unexpected pretrained weights")
        tokenizer = DistilBertTokenizerFast.from_pretrained(
            SOURCE, local_files_only=True
        )
        model = DistilBertForSequenceClassification.from_pretrained(
            SOURCE,
            num_labels=len(classes),
            local_files_only=True,
            use_safetensors=True,
            attn_implementation="eager",
        )
        lr = 5e-5
        if full:
            model.distilbert.requires_grad_(False)
            model.distilbert.transformer.layer[-1].requires_grad_(True)
            lr = 2e-4

    def loader(x: list[str], y: list[str], shuffle: bool) -> DataLoader:
        if kind == "lstm":
            ids, mask = encode(x, vocab)
        else:
            batch = tokenizer(
                x, padding=True, truncation=True, max_length=48, return_tensors="pt"
            )
            ids, mask = batch.input_ids, batch.attention_mask
            if full:
                ids = frozen_prefix(model, ids, mask)
        return DataLoader(
            TensorDataset(ids, mask, torch.tensor([classes.index(v) for v in y])),
            batch_size=64 if kind == "lstm" or full else 16,
            shuffle=shuffle,
        )

    batches = loader(train, labels, True)
    valid = loader(val, truth, False)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    history = []
    best = float("inf")
    stale = 0
    path = out / "best.pt"
    for epoch in range((12 if kind == "lstm" else 3) if full else 2):
        record = {"epoch": epoch + 1}
        for training, data in [(True, batches), (False, valid)]:
            model.train(training)
            loss_sum = correct = 0
            with torch.set_grad_enabled(training):
                for ids, mask, y in data:
                    if training:
                        optimizer.zero_grad(set_to_none=True)
                    if kind == "lstm":
                        logits = model(ids, mask)
                    elif full:
                        logits = classify(model, ids, mask)
                    else:
                        logits = model(ids, mask).logits
                    loss = nn.functional.cross_entropy(logits, y)
                    if training:
                        loss.backward()
                        nn.utils.clip_grad_norm_(
                            model.parameters(), 1.0, error_if_nonfinite=True
                        )
                        optimizer.step()
                    loss_sum += loss.item() * len(y)
                    correct += (logits.argmax(1) == y).sum().item()
            prefix = "train" if training else "validation"
            record[prefix + "_loss"] = loss_sum / len(data.dataset)
            record[prefix + "_accuracy"] = correct / len(data.dataset)
        print(record, flush=True)
        history.append(record)
        if record["validation_loss"] < best:
            best = record["validation_loss"]
            stale = 0
            torch.save(model.state_dict(), path)
        else:
            stale += 1
            if stale >= 2:
                break
    model.load_state_dict(torch.load(path, weights_only=True))
    (out / "run.json").write_text(
        json.dumps(
            {
                "history": history,
                "labels": classes,
                "vocab": vocab,
                "seed": SEED,
                "split": SPLIT,
                "sha256": digest(path),
                "lr": lr,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["lstm", "distilbert"])
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    run(args.kind, args.full)

"""Generate Phase 2 row assignments and an aggregate audit from pinned bytes."""

import csv
import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
from statistics import median

from scripts.acquire_bitext import MANIFEST, ROOT, validate_csv

SEED = 42
TARGET = {"train": 0.70, "validation": 0.15, "test": 0.15}


def clean(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", re.sub(r"\d+", "0", clean(text).casefold()))


def groups(texts: list[str]) -> list[int]:
    """Connected components at token-set Jaccard >= 17/20."""
    parent = list(range(len(texts)))

    def root(i: int) -> int:
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    index = defaultdict(list)
    sets = [set(tokens(text)) for text in texts]
    frequency = Counter(word for words in sets for word in words)
    for i, words in enumerate(sets):
        if not words:
            raise ValueError(f"No tokens in record {i}")
        # A qualifying pair shares >= ceil(.85 * size) words on each side.
        # Its smallest shared word must therefore occur in both prefixes.
        prefix = sorted(words, key=lambda w: (frequency[w], w))[
            : len(words) * 3 // 20 + 1
        ]
        for j in {j for word in prefix for j in index[word]}:
            other = sets[j]
            if 20 * len(words & other) >= 17 * len(words | other):
                a, b = root(i), root(j)
                parent[max(a, b)] = min(a, b)
        for word in prefix:
            index[word].append(i)
    return [root(i) for i in range(len(texts))]


def assign(ids: list[int], labels: list[str]) -> dict[int, str]:
    """Place large components first, minimizing squared per-class count errors."""
    totals = Counter(labels)
    counts = defaultdict(Counter)
    for g, label in zip(ids, labels, strict=True):
        counts[g][label] += 1
    order = list(counts)
    Random(SEED).shuffle(order)
    used = {s: Counter() for s in TARGET}
    result = {}
    for g in sorted(order, key=lambda g: -counts[g].total()):

        def cost(s: str, g: int = g) -> float:
            return sum(
                n * (2 * (used[s][k] - TARGET[s] * totals[k]) + n)
                for k, n in counts[g].items()
            )

        result[g] = min(TARGET, key=cost)
        used[result[g]].update(counts[g])
    return result


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    snap = manifest["snapshot"]
    path = (
        Path(os.getenv("BITEXT_DATA_DIR", ROOT / "data/raw"))
        / f"bitext-{snap['revision']}.csv"
    )
    validate_csv(path, manifest, snap)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    texts = [r["instruction"] for r in rows]
    labels = [r["intent"] for r in rows]
    ids = groups(texts)
    mapping = assign(ids, labels)
    balance = {s: Counter() for s in TARGET}
    vocab = set()
    memberships = defaultdict(set)
    out = ROOT / "data/processed"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "bitext.v1.csv").open("w", newline="", encoding="utf8") as file:
        writer = csv.writer(file)
        writer.writerow(["row", "group", "split", "instruction", "intent"])
        for i, g in enumerate(ids):
            s = mapping[g]
            memberships[g].add(s)
            balance[s][labels[i]] += 1
            if s == "train":
                vocab.update(tokens(texts[i]))
            writer.writerow([i, g, s, clean(texts[i]), labels[i]])
    if any(set(c) != set(labels) for c in balance.values()) or any(
        len(v) > 1 for v in memberships.values()
    ):
        raise ValueError("Missing class or split leakage")
    lengths = list(map(len, texts))
    lines = [
        "# Bitext v1 split audit",
        "",
        f"Source SHA-256 `{snap['sha256']}`",
        "",
        f"All {len(rows):,} records retained. Blank fields by column (after trimming)",
        "",
        *[
            f"- {k} — {sum(not r[k].strip() for r in rows)}"
            for k in manifest["columns"]
        ],
        "",
        f"Repeated full rows beyond first occurrence — {len(rows) - len({tuple(r.values()) for r in rows})}. Repeated raw instructions — {len(rows) - len(set(texts))}. Repeated normalized token sequences — {len(rows) - len({tuple(tokens(t)) for t in texts})}.",
        "",
        f"Raw instruction characters (min / median / max) — {min(lengths)} / {median(lengths)} / {max(lengths)}. Training vocabulary — {len(vocab):,} distinct normalized tokens.",
        "",
        f"{len(mapping):,} groups, {sum(n > 1 for n in Counter(ids).values()):,} with multiple rows. Largest group — {max(Counter(ids).values())} rows. Groups crossing splits — 0.",
        "",
        "| Intent | Train | Validation | Test |",
        "|---|---:|---:|---:|",
    ]
    for k in sorted(set(labels)):
        lines.append(
            f"| {k} | " + " | ".join(str(c[k]) for c in balance.values()) + " |"
        )
    lines.append(
        "| Total | " + " | ".join(str(c.total()) for c in balance.values()) + " |"
    )
    (ROOT / "docs/SPLIT_REPORT.md").write_text("\n".join(lines) + "\n")
    record = {
        "version": 1,
        "source_sha256": snap["sha256"],
        "seed": SEED,
        "targets": TARGET,
        "jaccard": 0.85,
        "group_by_row": ids,
        "split_by_group": mapping,
    }
    (ROOT / "configs/splits.v1.json").write_text(json.dumps(record) + "\n")


if __name__ == "__main__":
    main()

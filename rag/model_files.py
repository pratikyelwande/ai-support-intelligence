"""Explicit download and checksum verification of the local RAG models."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
MODELS = json.loads((ROOT / "models.json").read_text())
CACHE = ROOT.parent / ".cache/rag"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified(model: str, *, download: bool = False) -> Path:
    spec = MODELS[model]
    directory = CACHE / model
    for name, sha in spec["files"].items():
        target = directory / name
        if target.is_file() and digest(target) == sha:
            continue
        if not download:
            raise ValueError(f"Missing or corrupt RAG file {model}/{name}")
        url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}"
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            partial = Path(tmp.name)
        try:
            with urlopen(url, timeout=60) as source, partial.open("wb") as out:
                shutil.copyfileobj(source, out)
            if digest(partial) != sha:
                raise ValueError(f"Unexpected digest for {name}")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    return directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embeddings-only", action="store_true")
    args = parser.parse_args()
    for name in ["minilm"] if args.embeddings_only else ["minilm", "smol"]:
        print("Verified", verified(name, download=True))

"""Inspect, pin and reproduce the public Bitext CSV without executing dataset code."""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "configs" / "bitext.v1.json"
DATASET = "bitext/Bitext-customer-support-llm-chatbot-training-dataset"
SOURCE = f"https://huggingface.co/datasets/{DATASET}"
API = f"https://huggingface.co/api/datasets/{DATASET}"
MAX_BYTES = 64 * 1024 * 1024


class ValidationError(ValueError):
    """Safe to show to the operator. Never include ticket text or signed URLs."""


def check_snapshot(snapshot: dict) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", snapshot["revision"]):
        raise ValidationError("Expected a full Hub commit SHA.")
    license_id = snapshot["license"]
    if (
        not isinstance(license_id, str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", license_id)
        or license_id in {"unknown", "other", "none"}
    ):
        raise ValidationError("Dataset card must identify one explicit license.")
    filename = Path(snapshot["filename"])
    if (
        filename.is_absolute()
        or ".." in filename.parts
        or filename.suffix.lower() != ".csv"
    ):
        raise ValidationError("Expected a relative CSV filename.")
    if not re.fullmatch(r"[0-9a-f]{64}", snapshot["sha256"] or ""):
        raise ValidationError("Missing or invalid SHA-256 for the CSV.")


def inspect_source(revision: str | None = None) -> dict:
    """Read the card and LFS metadata for the same commit."""
    if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValidationError("Specify the full commit SHA from --inspect.")
    url = API if revision is None else f"{API}/revision/{revision}"
    with urlopen(f"{url}?blobs=true", timeout=30) as response:
        info = json.loads(response.read(2 * 1024 * 1024))
    if info["id"] != DATASET or (revision and info["sha"] != revision):
        raise ValidationError("Unexpected Hub dataset or revision.")
    files = [f for f in info["siblings"] if f["rfilename"].lower().endswith(".csv")]
    if len(files) != 1:
        raise ValidationError("Expected exactly one CSV. Review the dataset layout.")
    card = info.get("cardData") or info.get("card_data") or {}
    license_id = card.get("license")
    if isinstance(license_id, list) and len(license_id) == 1:
        license_id = license_id[0]
    snapshot = {
        "revision": info["sha"],
        "license": license_id,
        "filename": files[0]["rfilename"],
        "sha256": (files[0].get("lfs") or {}).get("sha256"),
    }
    check_snapshot(snapshot)
    return snapshot


def validate_csv(path: Path, manifest: dict, snapshot: dict) -> dict:
    """Measure the unmodified CSV and reject drift before publishing a file."""
    with path.open("rb") as raw:
        if hashlib.file_digest(raw, "sha256").hexdigest() != snapshot["sha256"]:
            raise ValidationError("CSV SHA-256 mismatch.")
    intents = set()
    rows = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        columns = next(reader, None)
        if columns != manifest["columns"]:
            raise ValidationError("Unexpected CSV header.")
        text, label = columns.index("instruction"), columns.index("intent")
        for row in reader:
            if (
                len(row) != len(columns)
                or not row[text].strip()
                or not row[label].strip()
            ):
                raise ValidationError(
                    f"Invalid record ending at line {reader.line_num}."
                )
            intents.add(row[label])
            rows += 1
    if not rows or len(intents) != manifest["expected_intents"]:
        raise ValidationError("Empty dataset or unexpected number of intents.")
    counts = {"rows": rows, "intents": len(intents)}
    if "counts" in snapshot and counts != snapshot["counts"]:
        raise ValidationError("Dataset counts differ from the manifest.")
    return counts


def download(path: Path, manifest: dict, snapshot: dict) -> dict:
    """Stage bytes beside the destination. Never overwrite a cached dataset."""
    filename = quote(snapshot["filename"])
    url = f"{SOURCE}/resolve/{snapshot['revision']}/{filename}"
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix="bitext-", suffix=".csv") as tmp:
        with urlopen(url, timeout=60) as response:
            while chunk := response.read(1024 * 1024):
                if tmp.tell() + len(chunk) > MAX_BYTES:
                    raise ValidationError("CSV exceeded the 64 MiB download limit.")
                tmp.write(chunk)
        tmp.flush()
        counts = validate_csv(Path(tmp.name), manifest, snapshot)
        os.link(tmp.name, path)
    return counts


def write_manifest(manifest: dict) -> None:
    """Replace the manifest only after validation and a complete write."""
    with NamedTemporaryFile(
        "w", dir=MANIFEST.parent, encoding="utf-8", delete_on_close=False
    ) as tmp:
        json.dump(manifest, tmp, indent=2)
        tmp.write("\n")
        tmp.close()
        os.replace(tmp.name, MANIFEST)


def acquire(
    directory: Path, revision: str | None, expected_license: str | None
) -> dict:
    """Bootstrap once with a reviewed revision or reproduce the locked snapshot."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest["manifest_version"] != 1 or manifest["source"] != SOURCE:
        raise ValidationError("Unexpected manifest version or source.")
    snapshot = manifest["snapshot"]
    if revision is not None:
        if snapshot is not None:
            raise ValidationError(
                "Already pinned. Review a new manifest version to change it."
            )
        snapshot = inspect_source(revision)
        if snapshot["license"] != expected_license:
            raise ValidationError("Dataset license differs from the reviewed license.")
    elif snapshot is None:
        raise ValidationError(
            "No snapshot pinned. Run --inspect and review the card before --lock."
        )
    else:
        check_snapshot(snapshot)
        if not isinstance(snapshot.get("counts"), dict):
            raise ValidationError("Missing pinned counts.")

    path = directory / f"bitext-{snapshot['revision']}.csv"
    if path.exists():
        counts = validate_csv(path, manifest, snapshot)
    else:
        if revision is None:
            pinned = {k: v for k, v in snapshot.items() if k != "counts"}
            if inspect_source(snapshot["revision"]) != pinned:
                raise ValidationError(
                    "Upstream revision metadata differs from the manifest."
                )
        counts = download(path, manifest, snapshot)

    if revision is not None:
        manifest["snapshot"] = {**snapshot, "counts": counts}
        write_manifest(manifest)
    return {"file": path.name, "sha256": snapshot["sha256"], **counts}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--inspect", action="store_true", help="Show current metadata only."
    )
    mode.add_argument(
        "--lock", metavar="SHA", help="Pin this commit in the unpinned manifest."
    )
    parser.add_argument(
        "--expect-license", metavar="ID", help="Reviewed license ID for --lock."
    )
    args = parser.parse_args()
    if (args.lock is None) != (args.expect_license is None):
        parser.error("--lock and --expect-license must be used together")
    directory = Path(os.getenv("BITEXT_DATA_DIR", ROOT / "data" / "raw"))
    try:
        if args.inspect:
            result = inspect_source()
            result["card"] = f"{SOURCE}/blob/{result['revision']}/README.md"
        else:
            result = acquire(directory, args.lock, args.expect_license)
    except ValidationError as exc:
        error = str(exc)
    except HTTPError as exc:
        error = f"Hub request failed (HTTP {exc.code})."
    except (URLError, TimeoutError, HTTPException):
        error = "Hub request failed. Check network access to Hugging Face and its file host."
    except OSError:
        error = "I/O failure. Check local files and permissions."
    except (KeyError, AttributeError, TypeError, ValueError, csv.Error):
        error = "Malformed manifest, Hub metadata or CSV."
    else:
        print(json.dumps(result))
        return 0
    print(json.dumps({"error": error}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

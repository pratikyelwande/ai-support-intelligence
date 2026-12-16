# Phase 1 · Bitext acquisition

[Bitext customer support dataset on Hugging Face](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) · [Version 1 manifest](../configs/bitext.v1.json) · [Acquisition script](../scripts/acquire_bitext.py)

## Verified snapshot

Bitext's [pinned dataset card](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset/blob/430d1a89bd93bd1fa23c16f29dd53e73f0087443/README.md) identifies intent detection as a use case and declares [CDLA-Sharing 1.0](https://cdla.dev/sharing-1-0/). The license permits local computational use. If publishing data, preserve attribution and notices, provide the unchanged license or a link, and mark modified files. Keep the CSV out of Git.

The CSV contains **26,872 data rows and 27 distinct intents**. Its SHA-256 matches the Hub LFS digest `6f81102b0100b97b8468eb04368033a23206bf1fde9d53500d5806ec1001a434`.

## Initial pin record

After the [environment setup](../README.md#phase-1-quick-start), the following commands identified the source and pinned it after license review. The lock command is for an empty snapshot only. Review any future revision separately in a new manifest version.

```sh
uv run --locked python scripts/acquire_bitext.py --inspect
uv run --locked python scripts/acquire_bitext.py --lock 430d1a89bd93bd1fa23c16f29dd53e73f0087443 --expect-license cdla-sharing-1.0
```

## Reproduce a pinned snapshot

```sh
uv run --locked python scripts/acquire_bitext.py
```

This verifies an existing `data/raw/bitext-<commit>.csv` offline or fetches the pinned file after comparing Hub metadata with the manifest. It refuses to follow the latest branch or overwrite corrupt local data. Use a fresh directory to check a second download without disturbing the original.

```sh
repeat_dir="$(mktemp -d)"
BITEXT_DATA_DIR="$repeat_dir" uv run --locked python scripts/acquire_bitext.py
cmp data/raw/bitext-*.csv "$repeat_dir"/bitext-*.csv
git check-ignore data/raw/bitext-*.csv
```

Compare the JSON results from both runs. The SHA-256 and counts must match. The optional directory setting in [`.env.example`](../.env.example) is read from the process environment. Export it explicitly if needed.

## Validation and limits

The downloader expects one CSV with a Hub LFS SHA-256. It stages at most 64 MiB and checks that digest before parsing. A successful run preserves the source bytes. It requires a UTF-8 header in the following order, consistent field counts, nonblank instructions and intents, and 27 distinct intents.

| Column | Purpose |
| --- | --- |
| `flags` | Source metadata |
| `instruction` | Future classifier input |
| `category` | Grouping metadata, excluded from classifier features |
| `intent` | Future classification target |
| `response` | Reference reply, excluded from classifier features |

Bitext is synthetic and template-heavy. Similar phrasing may inflate later evaluation results. No cleaning, duplicate grouping, splitting or modeling occurs here.

## Verification record

Tested with Python 3.12.14 and uv 0.13.9 on Linux. In the cloud shell the default tool directories were read-only, so the following settings keep caches inside the ignored `.cache/` directory.

```sh
export UV_CACHE_DIR="$PWD/.cache/uv" UV_TOOL_DIR="$PWD/.cache/uv-tools" UV_SYSTEM_CERTS=true
uv sync --locked --python 3.12
uv pip check
uv run --locked pytest -q
uv run --locked python -m pytest -q
uvx ruff@0.17.7 check scripts tests
uvx ruff@0.17.7 format --check scripts tests
```

- Dependency, lint and format checks passed. Both pytest entry points passed the same 26 offline tests after configuring the project root on pytest's import path. Tests cover pinning, cached verification, re-downloads, metadata and license drift, malformed CSVs, corruption, size limits and error redaction.
- Live inspection succeeded after the earlier proxy failure. The initial download, cached verification and independent download passed all digest, schema and count checks. `cmp` confirmed identical bytes and `git check-ignore` confirmed the raw file is ignored.

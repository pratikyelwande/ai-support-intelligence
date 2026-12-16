# Phase 1 · Bitext acquisition

[Bitext customer support dataset on Hugging Face](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) · [Version 1 manifest](../configs/bitext.v1.json) · [Acquisition script](../scripts/acquire_bitext.py)

The [Bitext dataset card at the pinned revision](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset/blob/430d1a89bd93bd1fa23c16f29dd53e73f0087443/README.md) specifies 26,872 question/answer pairs and 27 intents. These are the expected counts for version 1. The manifest records the full commit, filename, license and SHA-256 from the Hub. The acquisition script independently checks the file against those expectations.

Bitext provides the dataset under [CDLA-Sharing-1.0](https://spdx.org/licenses/CDLA-Sharing-1.0.html). Keep the CSV local. Before redistributing data, review section 3, including requirements to preserve attribution, use the same agreement and identify changes to enhanced data.

## Reproduce the pinned snapshot

Run from the repository root after the [environment setup](../README.md#phase-1-quick-start). No token or `.env` file is required. Restricted networks need HTTPS access to `huggingface.co` and the file delivery host. The observed redirect was to `us.aws.cdn.hf.co`.

```sh
uv run --locked python scripts/acquire_bitext.py
```

This verifies an existing `data/raw/bitext-<commit>.csv` offline or fetches the pinned file after comparing Hub metadata with the manifest. It refuses to follow the latest branch or overwrite corrupt local data. Use a fresh directory to check a second download without disturbing the original.

```sh
BITEXT_DATA_DIR="$(mktemp -d)" uv run --locked python scripts/acquire_bitext.py
```

Compare the JSON results from both runs. The SHA-256 and counts must match. The optional directory setting in [`.env.example`](../.env.example) is read from the process environment. Export it explicitly if needed.

## Reviewing a future snapshot

Use `uv run --locked python scripts/acquire_bitext.py --inspect` to see current metadata without downloading the CSV. Check the returned card at that exact revision and review its terms before changing the data version. The script only accepts `--lock <commit> --expect-license <license-id>` on an unpinned manifest. Preserve version 1 and review any new manifest separately.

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

- Dependency, lint and format checks passed. Both pytest entry points passed the same 27 offline tests after configuring the project root on pytest's import path. Tests cover pinning, cached verification, re-downloads, metadata and license drift, malformed CSVs, corruption, size limits and error redaction.
- Live `uv run --locked python scripts/acquire_bitext.py --inspect` succeeded after the initial network restriction was resolved. The first download attempt with `--lock 430d1a89bd93bd1fa23c16f29dd53e73f0087443 --expect-license cdla-sharing-1.0` was blocked by HTTP 403 on the file host. The pin uses the Hub metadata and card counts. File verification and repeat download are pending.

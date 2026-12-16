# AI-Powered Customer Support Automation & Ticket Intelligence

An e-commerce support platform in development for ticket classification, sentiment analysis, routing, retrieval-augmented response drafting and human review.

**Phase 1 is complete.** The pinned Bitext CSV passed verification with 26,872 rows and 27 intents. [Phase 2 split verification](docs/AI.md#phase-2-reproduction) is available.

Repository: `ai-support-intelligence`. Application: Support Intelligence AI.

## Phase 1 quick start

Run from the repository root with Python 3.12 and [uv](https://docs.astral.sh/uv/). The download script uses the Python standard library. The lockfile pins pytest and its dependencies for development.

```sh
# In Codex Cloud, use a writable cache and the system certificate store.
export UV_CACHE_DIR="$PWD/.cache/uv" UV_SYSTEM_CERTS=true
uv sync --locked --python 3.12
uv run --locked pytest -q
uv run --locked python scripts/acquire_bitext.py
```

Tests use synthetic data offline. The last command downloads the pinned CSV if absent or verifies the local copy. See the [Bitext acquisition guide](docs/DATASET.md) for license terms and verification results. Keep raw data out of Git.

## Start here
- [Phase 4 model selection and holdout results](docs/AI.md#phase-4-full-comparison)
- [Phase 3 baseline results and reproduction](docs/AI.md#phase-3-intent-baselines)
- [Master development plan](PLAN.md)
- [Codex repository instructions](AGENTS.md)
- [Architecture, API and data model](docs/ARCHITECTURE.md)
- [Frontend specification](docs/FRONTEND.md)
- [AI training and evaluation](docs/AI.md)
- [Codex kickoff prompt](CODEX_PROMPT.md)

Planned stack includes Python, scikit-learn, PyTorch, Hugging Face Transformers, Sentence Transformers, FAISS, FastAPI, PostgreSQL, SQLAlchemy, React, TypeScript, Vite, Tailwind CSS, shadcn/ui and Recharts. The design supports a local or API-based LLM and Linux deployment without Docker or microservices initially.

The roadmap covers reproducible baselines, deep learning, transformer fine-tuning, RAG, model evaluation, tested APIs and a working UI. Use measured results only in a résumé. The project title does not guarantee ATS acceptance.

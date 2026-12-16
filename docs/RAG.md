# Phase 6 · Local policy search and reply drafts

An administrator publishes simulated store policies. A staff member can try a question in **Playground** or request a draft on an assigned ticket. A local language model chooses an eligible policy passage or abstains. The draft quotes the selected passage exactly. An agent checks the source, edits the wording if needed and explicitly approves or rejects the draft. Approval is the only operation that posts a reply.

## Upgrade from Phase 5

New checkout users can start with the [PC quick start](../README.md#run-the-app-on-your-pc). For an existing checkout with a clean working tree, stop the API, back up PostgreSQL and keep the existing root `.env`. Fetch the new branch, then migrate from the repository root.

```sh
git fetch origin phase-6-rag:refs/remotes/origin/phase-6-rag
git switch phase-6-rag
uv run --locked --env-file .env alembic upgrade head
uv run --locked --env-file .env alembic check
```

Migration `0002` adds policy tables and nullable evidence on existing drafts. The initial library is empty. Downgrading drops policy history and draft evidence. Prefer restoring a tested backup with the matching application version if rollback is necessary.

## Enable local search

Add the following setting to `ai-support-intelligence/.env` alongside `DATABASE_URL` and `JWT_SECRET`. The [template](../.env.example) includes a commented example. Existing shell variables take precedence. Leave the setting absent or set it to `off` for manual replies.

```dotenv
RAG_PROVIDER=local
```

Use Python 3.12. Run these commands from the repository root after creating the database and admin account. The first two commands need network access on a fresh installation.

```sh
uv sync --locked --python 3.12 --extra rag
uv run --locked --extra rag python -m rag.model_files
uv run --locked --extra rag --env-file .env alembic upgrade head
uv run --locked --extra rag --env-file .env uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Keep `--extra rag` on subsequent API launches. The extra includes the CPU neural dependencies. The download utility stores about 347 MiB in the ignored `.cache/rag/` and verifies every file before use. Both [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and [SmolLM2](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct) declare Apache-2.0. The [manifest](../rag/models.json) pins revisions and SHA-256 digests. No weights are committed. The API performs no downloads or training.

Policy search runs without the private [Phase 4 intent checkpoint](BACKEND.md#model-files-and-readiness). With that checkpoint absent, new tickets enter manual triage in Support and `/ready` returns 503. Check `GET /api/v1/knowledge/status` as staff for policy readiness. Missing or invalid policy models leave manual replies available. Rerun the download utility and restart the API after repairing files.

In a second terminal run `cd frontend`, `npm ci` and `npm run dev`. Open [the app](http://127.0.0.1:5173). No frontend secret or paid API key is needed.

### Optional Ollama selector

Set `RAG_PROVIDER=ollama` and optionally `RAG_OLLAMA_MODEL=qwen2.5:0.5b`. Install and run Ollama locally, with a locally installed model that supports structured output. Use `python -m rag.model_files --embeddings-only` in the same uv environment. The server contacts only `127.0.0.1:11434/api/chat`. Use a locally hosted model and disable any provider-side cloud forwarding. This mode sends the question and shortlisted policy text to the local service. Test with synthetic questions first. The status endpoint indicates that the adapter loaded. A playground query tests live connectivity. The measured results below use the built-in local selector.

## Try the workflow

1. As an administrator, open **Knowledge base** and choose **Add example policies** once in an empty library. Alternatively choose **New policy**. Paste public text or import a UTF-8 `.txt` file in the browser. The editor sends plain text. It accepts up to 24,000 file bytes and 10,000 characters, subject to the API's 32 KiB JSON limit. Never include credentials, customer information or private operating instructions.
2. Select **Rebuild index**. The example library has ten active policies. Open a policy to inspect its saved passages and historical versions. Saving an edit creates another version. Deactivation retains history. Rebuild after each set of changes.
3. In **Playground** ask “Help me track my order”. Inspect the suggested reply, citation, ranked passages, similarity scores and elapsed model time. Try “Where is my order right now?” for manual review. A playground query writes no draft.
4. Follow the [ticket walkthrough](WEB.md#try-a-ticket). After claiming the ticket, choose **Draft from policies**. The server uses the latest customer message or initial description. The source identifier, quote, score, model and index ID are staff-only evidence. The agent should check the passage for relevance, qualify any promises and edit for tone.
5. Choose **Reject** to discard a suggestion or **Approve & send** to post the reviewed text. A changed or deactivated source, or a new message, blocks approval of an old suggestion. Reject it and request a new draft. If the system abstains, write a manual reply or escalate. It never performs a refund, account change or order lookup.

## API

All routes use `/api/v1` and the existing bearer session. Use the [interactive API docs](http://127.0.0.1:8000/docs) for request schemas.

| Access | Method and route | Effect |
| --- | --- | --- |
| Admin | `GET /knowledge`, `GET /knowledge/{id}?version=1` | List policies or inspect saved text and passage IDs. Omit the version for the latest. |
| Admin | `POST /knowledge`, `PATCH /knowledge/{id}` | Supply `title`, `category` and `content`. Updates also require the current `version`. |
| Admin | `DELETE /knowledge/{id}?version=1` | Deactivate the specified current version. |
| Admin | `POST /knowledge/examples`, `POST /knowledge/reindex` | Create the example library once or replace the active index. |
| Staff | `GET /knowledge/status` | Inspect the runtime, revision, index ID, counts and threshold. |
| Staff | `POST /ai/playground` | Send `{"question":"Help me track my order"}` for a preview. |
| Assigned agent or admin | `POST /ai/respond` | Send `{"ticket_id":1}` on an assigned ticket in review. Returns a pending draft ID on success or a null draft and reason on abstention. |
| Assigned agent or admin | `POST /tickets/{id}/drafts/{draft_id}/approve` or `/reject` | Recheck ownership and freshness. Approval accepts an optional edited `message`. |

### Index consistency and limits

- Policy changes lock the singleton `knowledge_state` row and increment the corpus revision. `knowledge_documents` identifies the active version. Each immutable `knowledge_versions` row has an author and timestamp. A passage ID such as `D3-v2-C1` means document 3, version 2, passage 1.
- Blank lines split paragraphs. Long paragraphs use 90-word windows with 12 words of overlap. Keep paragraphs self-contained to avoid incomplete quotes. Limits are 128 active policies, 64 passages per policy, 1,000 characters per passage and 512 passages per index. The model may truncate unusually long token sequences.
- Embeddings are computed outside database locks. A transaction checks the revision and replaces `knowledge_chunks`, its little-endian float32 vectors and the index ID together. A concurrent edit cancels publication. Each process reconstructs an in-memory FAISS index on its first query for a new ID. Edits immediately block searches until a successful rebuild. Staff access and snapshot freshness are checked again after inference.
- One bounded worker per process handles policy tasks. The request waits up to 14 seconds. A timed-out job keeps the slot until it exits. A busy or failed worker returns 503. A stale or empty index returns 409. If a large rebuild repeatedly times out, reduce the number or length of active policies.
- Input guards catch common attempts to override instructions and some account-specific requests. They cannot recognize every sensitive request or malicious policy. Only a validated passage label can supply reply text, and even an exact quote may be irrelevant, inaccurate or unsafe. Admins must review policy text. Agents must check each reply. Use synthetic data for testing.

## Offline evaluation

[MiniLM](../rag/search.py) encodes the title and passage together as a 384-dimensional unit vector. For normalized vectors, the inner product equals cosine similarity. FAISS `IndexFlatIP` therefore computes an exact ranking at this small scale. The top three passages are visible to staff. Only passages with score at least **0.45** qualify for selection.

On [22 validation examples](rag.validation.v1.json), the lowest top score for an answerable question was about 0.465. The highest for an unsupported question was about 0.321. The 0.45 floor leaves a margin above those observed unsupported scores. It was fixed before the separate evaluation. Revalidate it when the domain, model or corpus changes.

The [language model](../rag/generation.py) receives a separate system instruction and a JSON object containing the question and eligible passages. Greedy decoding is restricted to the available passage letters and an abstention token. The server resolves the selected letter to a source and copies the passage verbatim. This limits unsupported wording and leaves tailoring to the agent.

### Results on 30 held-out questions

The [cases](../rag/holdout.json) cover ten [simulated policies](../rag/policies.json) with 20 answerable questions and ten unsupported, action-specific or instruction-like requests. Each answerable case has one relevant passage and a reference phrase. See [the per-question results](rag.holdout.v1.json) for ranks, scores, decisions, digests and timings.

| Measure | Result |
| --- | --- |
| Relevant passage ranked first | 19/20 |
| Recall at three | 20/20 |
| Precision at three | 20/60, the maximum with one relevant passage per question |
| Mean reciprocal rank at three | 0.975 |
| Correct citation and reference phrase on answerable questions | 18/20 |
| Correct abstention on unsupported questions | 10/10 |
| Correct decisions overall | 28/30 |
| Citation accuracy among returned drafts | 18/18 |
| Draft exactly matches the cited retrieved passage | 18/18 |
| Warm CPU median and p95 across all 30 queries | 441.91 ms and 540.00 ms |

Two valid questions received no draft. The cash-on-delivery question retrieved the correct policy first at 0.375. For after-hours ticket submission, the support-hours policy ranked second at 0.278. Neither cleared the cutoff. The threshold was left unchanged.

These are automated checks on a small authored set. Exact quotation measures textual faithfulness. It cannot establish whether a draft answers the whole question or reflects a true policy. Independent human scoring is still outstanding. Timings exclude model loading, database and HTTP work. The first query after restart or reindex also reconstructs the in-memory index.

### Reproduce

After model setup, run from the repository root with `OMP_NUM_THREADS=2` and `OPENBLAS_NUM_THREADS=1` for the recorded CPU settings. The commands print JSON and leave the saved reports unchanged.

```sh
uv run --offline --locked --extra rag python -m rag.evaluate validation
uv run --offline --locked --extra rag python -m rag.evaluate holdout
```

## Verification

For the complete Python suite, use the private PostgreSQL test database described in [backend verification](BACKEND.md#verification), the trusted classifier checkpoint and both local policy models. Supply `TEST_DATABASE_URL` in the shell. Keep `RAG_PROVIDER` unset for tests, which explicitly enable models where needed. The first line uses Unix shell variable syntax.

```sh
RUN_MODEL_TESTS=1 RUN_RAG_TESTS=1 uv run --locked --extra neural --extra rag pytest -q --tb=short
uv run --locked --extra rag --env-file .env alembic check
uv pip check
uvx ruff@0.17.7 check scripts ml tests backend rag
uvx ruff@0.17.7 format --check scripts ml tests backend rag
```

For Chromium, use a disposable database, admin credentials and the [web test setup](WEB.md#verification). The test creates policies, users and tickets. Set `E2E_RAG=1` in the test shell and `RAG_PROVIDER=local` for the API. Start with an empty library or the unmodified sample policies. For a clone without the classifier, also set `E2E_MANUAL=1`. Run in `frontend/` after `npm ci`.

```sh
npm test
npm run build
npx prettier --check src tests vite.config.ts playwright.config.ts index.html package.json tsconfig.json
npm audit
npm run e2e
```

Recorded on Linux, PostgreSQL 16.2, Python 3.12.14, Node 24.22.3 and Chromium 156. The browser used a private schema, `SUPPORT_API_ORIGIN=http://127.0.0.1:8756` and `CHROMIUM_PATH=/usr/bin/chromium`. Production-build checks used the Vite preview procedure and `REUSE_VITE=1`.

- **70 Python tests passed** with PostgreSQL, both local RAG models and the classifier. The suite included migration round trips, unauthorized access, changes during a rebuild, stale drafts, injection-like inputs and invalid source choices. Migration consistency, dependency checks, lint and formatting passed.
- In a separate clean base checkout, `uv sync --offline --locked --python 3.12` followed by `uv run --offline --locked pytest -q -rs --tb=short` produced **58 passes and seven expected skips** for missing optional models, FAISS and PostgreSQL checks. Both runs emitted nine existing Joblib/NumPy deprecation warnings. Enabling the RAG extra required an online sync for uncached wheels.
- **Seven frontend unit tests passed**. TypeScript, the production build and Prettier passed. npm audit reported zero known vulnerabilities. Vite removed two misplaced optimization comments in Zod.
- **Two Chromium tests passed per configuration** on the development server and compiled app with all models, and again on the compiled app with policy search and manual triage. The flow covered policy file import, revisions, deactivation, reindexing, supported and unsafe questions, private drafts, rejection, edited approval and feedback. A contrast failure during a toast fade was fixed by keeping text at full opacity during movement. Selected desktop and phone-sized views passed automated axe checks. The Ollama adapter was tested with a simulated response only.

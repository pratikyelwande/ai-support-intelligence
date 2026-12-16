# Phase 7 release checks

This release was rehearsed on Linux over loopback HTTPS. Use the [PC setup](../README.md#run-the-app-on-your-pc) to explore the UI, the automated check below for a repeatable demo, or the [operations guide](OPERATIONS.md) to prepare a Linux host.

## Upgrade an existing checkout

Stop the API, back up PostgreSQL and keep your private `.env` beside `pyproject.toml`. Start with a clean working tree. These commands assume the Phase 7 branch is new to your checkout.

```sh
git fetch origin phase-7-reliability:refs/remotes/origin/phase-7-reliability
git switch --track origin/phase-7-reliability
uv sync --locked --python 3.12
uv run --locked --env-file .env alembic upgrade head
uv run --locked --env-file .env alembic check
npm ci --prefix frontend
```

Phase 6 databases remain at `0002`. Phase 5 databases gain policy tables and draft evidence. Follow the [local model setup](RAG.md#enable-local-search) to restore the optional dependencies after a base sync. Keep `--extra rag` on subsequent uv commands that use policy models. Only the API needs credentials.

## Reproduce the demo

Use a dedicated empty PostgreSQL database that the test role owns. Run `createdb support_test` once or create it with pgAdmin. Set `TEST_DATABASE_URL` in the test shell. For Unix peer authentication use `export TEST_DATABASE_URL=postgresql+psycopg:///support_test`. For PowerShell use `$env:TEST_DATABASE_URL = 'postgresql+psycopg://localhost:5432/support_test'` with a local login and a PostgreSQL password file if needed. Keep credentials out of shell history. Never use a live database.

Run these commands from the repository root with uv, Python 3.12 and Node 24. The first installation needs network access. For an existing Chromium installation, set `CHROMIUM_PATH` to the browser executable and skip the Playwright download. Port 5176 must be free for the preview.

```sh
uv sync --locked --python 3.12
npm ci --prefix frontend
cd frontend
npm test
npm run build
npx --no-install playwright install chromium
cd ..
uv run --locked --offline pytest -q -rs --tb=short
uv run --locked --offline python -m scripts.release_demo --mode manual --browser
```

The [runner](../scripts/release_demo.py) creates a random schema, migrates it, checks for schema drift and starts Uvicorn with disposable credentials on loopback. It checks liveness, readiness, denied access and authenticated requests. Chromium tests the compiled app, keyboard navigation, selected axe accessibility checks and a customer, administrator and agent completing a ticket with an explicitly approved reply. The runner drops its own schema on normal exit and handled failures. An abrupt process kill can leave an unused `demo_` schema. Inspect ownership before cleanup.

### Optional model and HTTPS checks

The `rag` mode needs only the two [pinned policy models](../rag/models.json). The `full` mode adds the [private classifier and tokenizer](BACKEND.md#model-files-and-readiness). Install those assets before setting the full test flags. Set `OMP_NUM_THREADS=2` and `OPENBLAS_NUM_THREADS=1` for the recorded CPU configuration.

```sh
uv sync --locked --python 3.12 --extra rag
uv run --locked --extra rag python -m rag.model_files
uv run --locked --offline --extra rag python -m scripts.release_demo --mode rag --browser
```

For a full Linux rehearsal put Nginx and OpenSSL on `PATH` and use a new report filename. The commands below use Bash. The runner never replaces an existing report.

```sh
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 HF_HUB_OFFLINE=1
RUN_MODEL_TESTS=1 RUN_RAG_TESTS=1 uv run --locked --offline --extra neural --extra rag pytest -q -rs --tb=short
uv run --locked --offline --extra rag python -m scripts.release_demo --mode full --samples 25 --tls --browser --report .cache/local-release.json
```

The [TLS helper](../scripts/tls_proxy.py) tests the [Nginx configuration](../deploy/support.conf) with temporary paths, loopback listeners and a disposable certificate. The Python client trusts that certificate only. Playwright ignores certificate errors for the temporary HTTPS run. The checks include SPA routing, security headers, inaccessible API docs and probes, rejection of an oversized request, an expected intent, and a verified citation from ten fictional policies.

## Recorded local results

| Check | Result |
| --- | --- |
| Python with PostgreSQL, classifier, FAISS and local policy models | 77 passed, no skips |
| Clean checkout with PostgreSQL and only base dependencies | 66 passed, 6 skips for optional libraries and artifacts, including a skipped neural module |
| Frontend | 7 Vitest tests passed. TypeScript and the Vite production build passed. |
| Chromium | 2 passed on the base preview and 2 passed on full local HTTPS. Both passed again on a restored database under the restricted service role. |
| Dependency and style checks | uv package consistency, Ruff lint and formatting, Prettier and actionlint passed. uv reported no known vulnerabilities or adverse statuses in 69 packages. npm reported zero vulnerabilities. |
| Recovery | Custom-format backup restored into a new database. Revision `0002`, 27 routing rules and the synthetic department survived. Alembic found no drift. The runtime role could insert approved records and lacked schema creation and policy history update rights. |

The [CI workflow](../.github/workflows/ci.yml) runs the base checks on Ubuntu with PostgreSQL. It needs no model downloads, paid calls or application secrets. The equivalent local run used a clean export of the Git index, a private PostgreSQL socket and installed Chromium. For independent lint and audit checks run the following from the root after installing the locked dependencies.

```sh
uv pip check
uvx ruff@0.17.7 check backend ml rag scripts tests
uvx ruff@0.17.7 format --check backend ml rag scripts tests
(cd frontend && npx --no-install prettier --check src tests vite.config.ts playwright.config.ts index.html package.json tsconfig.json)
actionlint .github/workflows/ci.yml
uv audit --locked
npm audit --prefix frontend --audit-level=high
```

The initial audit flagged the previous model stack. The revised lock pins CPU PyTorch 2.15.0, Transformers 5.27.1 and Sentence Transformers 6.3.0. A neural equivalence test exposed a changed attention interface. Using the library's mask helper and complete final block fixed it. An idle HTTP connection timed out during the first longer HTTPS benchmark. The runner now closes that probe connection before timing. Both issues were retested.

The first hosted CI run caught horizontal scrolling immediately after reopening the dashboard sidebar. In two of eight local toggles the chart stayed at 1,113 pixels in a 937-pixel panel until its size observer ran. Switching the charts to native responsive sizing kept the chart within the panel on all eight repeat toggles. The browser test now checks the chart expands and returns to its original width as well as checking the page for overflow.

The Python runs emitted nine Joblib warnings about deprecated NumPy shape assignment. Vite stripped two invalid optimization comments in Zod. npm warned about esbuild's install script. The uv audit command is experimental and dependency advisories can change. These checks do not constitute a security assessment. System-level unit verification could not write to `/run/systemd` in the test environment. User-mode verification passed with the local interpreter path substituted. Host service activation, public DNS, public certificates and external traffic remain untested.

## Warm response times

[Raw samples and package versions](release-latency.v1.json) come from the full HTTPS run. Each route used one discarded warm-up followed by 25 sequential requests from an authenticated administrator on a reused connection. The client measured request serialization through response decoding, including the proxy, authorization and API work. Login, TLS setup, model loading, index construction and browser rendering are excluded.

| Route under `/api/v1` | Median (ms) | 95th percentile (ms) |
| --- | ---: | ---: |
| `GET /tickets` | 4.40 | 5.14 |
| `GET /analytics/overview` | 5.54 | 6.38 |
| `POST /ai/predict` | 35.84 | 43.12 |
| `POST /ai/playground` | 349.00 | 404.33 |

The queue was empty. Both AI routes used “Help me track my order”. The playground includes retrieval and local passage selection. These small, repeated measurements cannot establish throughput, concurrent capacity, internet latency or a service-level guarantee.

The host had a two-CPU quota, 8 GiB memory limit, PostgreSQL 16.2, Nginx 1.26.3, Python 3.12.14, uv 0.13.9, Node 24.22.3 and Chromium 156. The full environment occupied about 1.4 GiB, plus 256 MiB for the classifier, 346 MiB for policy models and 1.4 MiB for the built UI. Allow additional space for tokenizers, caches, databases and backups. These are observations from one machine.

## Model evidence and limitations

The [Phase 4 comparison](AI.md#phase-4-full-comparison) recorded 34 mistakes on 4,028 synthetic holdout examples. The [Phase 6 evaluation](RAG.md) returned a correct citation and reference phrase on 18 of 20 answerable cases and abstained on all 10 unsupported cases. The original runs are preserved at `94848e1` and `3e63ec4` respectively. Phase 7 verified compatibility without rerunning the effectiveness evaluations. The small scripted policy set lacks independent human scoring. Real support accuracy, customer satisfaction, cost savings, sentiment quality and live order actions remain unverified. Staff must approve customer-visible draft replies.

### Résumé examples

- Built a FastAPI, PostgreSQL and React support portal with role-based ticket review and a 27-intent DistilBERT classifier that achieved 99.16% macro F1 on a 4,028-example synthetic holdout.
- Implemented versioned FAISS policy retrieval and human-approved replies. All 18 returned drafts cited the correct passage in a 30-case simulated evaluation, with 10 of 10 unsupported requests deferred.

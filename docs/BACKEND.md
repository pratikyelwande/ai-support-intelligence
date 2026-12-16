# Phase 5A · Support API

Use [FastAPI's interactive API docs](http://127.0.0.1:8000/docs) after starting the service. The [OpenAPI schema](http://127.0.0.1:8000/openapi.json) describes the request and response fields. The [migration](../backend/alembic/versions/0001_ticket_workflow.py) defines the PostgreSQL schema. There is no live order, payment or email integration. [Phase 6](RAG.md) adds opt-in local language model calls and migration `0002`. Use the Phase 6 startup command to keep the policy dependencies installed when using the web app.

## Run locally

For the React app and a smaller installation without neural dependencies, use the [PC quick start](../README.md#run-the-app-on-your-pc). The commands here include the neural dependencies.

Install Git, Python 3.12, [uv](https://docs.astral.sh/uv/) and PostgreSQL. Create an empty database named `support` with pgAdmin or `createdb support`. Use a local development role with permission to create tables. In the repository root, run these commands in PowerShell or a Unix shell.

```sh
uv run --no-project --python 3.12 python scripts/init_env.py
uv sync --locked --extra neural --python 3.12
uv run --locked --extra neural --env-file .env alembic upgrade head
uv run --locked --extra neural --env-file .env alembic check
uv run --locked --extra neural --env-file .env python -m backend.create_admin
uv run --locked --extra neural --env-file .env uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

The first command creates **`.env` beside `pyproject.toml`** using [the public template](../.env.example). It generates a random signing key and prompts for the local PostgreSQL user and password. Password input is hidden. On Windows enter the database role you created. On Unix you can leave the user blank for same-user peer authentication. Edit `DATABASE_URL` in `.env` for other hosts, ports or names. The file stores local credentials in plain text. Restrict it to your account and never commit or share it. The script refuses to overwrite it.

The API, migrations and admin CLI read the process environment. The explicit `--env-file .env` flag loads the file for that command. Existing shell variables take precedence. There is no need to copy a cloud secret. Keep database credentials and signing keys out of the frontend and out of all `VITE_*` variables. A fresh clone can exercise the manual ticket workflow without weights as described below.

Run the administrator command once per administrator. It prompts for a name, email and password. Use synthetic accounts for development. Store a stable random JWT key outside Git across restarts. Changing the key invalidates signed access tokens. Refresh sessions are stored separately, so revoke them as well if rotating after a compromise.

### Model files and readiness

The [inference loader](../ml/inference/intent.py) verifies the selected v1 weights and tokenizer against [the selection report](selection.v1.json) before local CPU loading. No training or downloads happen at server startup. Restore these trusted files relative to the repository root before launch.

- `artifacts/neural/v1/full/distilbert/best.pt` is the selected fine-tuned checkpoint. Its SHA-256 is `c0bb731f67739fa74e45f540be1229ecf129940f0977eeb9535720bc0b498ad5`.
- `.cache/distil/` must contain `config.json`, `tokenizer.json`, `tokenizer_config.json` and `vocab.txt` from the [pinned model revision](AI.md#phase-4-cpu-smoke-experiments).

After restoring the files, stop the lightweight API and restart it from the repository root with the neural extra. Leave the database and `.env` in place.

```sh
uv sync --locked --extra neural --python 3.12
uv run --locked --extra neural --env-file .env uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

The weights are excluded from Git. A fresh clone needs a trusted copy or a matching [Phase 4 training run](AI.md#phase-4-full-comparison). A retrained checkpoint can differ. Validate any replacement as a separate release with its own selection manifest. Preserve the frozen comparison and its original environment at commit `94848e1`. The backend adds dependencies to the lockfile.

`GET /health` checks process liveness. `GET /ready/core` checks database access, migration `0002` and the exact set of 27 routing labels. `GET /ready` also requires a loaded classifier. `GET /ready/rag` needs core readiness, a loaded policy pipeline and a current, nonempty index. The two optional checks are independent. Neither performs inference. Use the [release demo](RELEASE.md) to exercise predictions and citations. A missing or mismatched checkpoint gives 503 readiness. With a healthy database, submissions still persist and enter human triage. Fix the files, restart, check readiness, then have an administrator retry eligible tickets. A model timeout or overloaded worker also escalates the ticket. One inference can run per process with a five-second wait. A timeout leaves the slot occupied until the actual worker returns.

## Try the customer-to-agent workflow

Use the `/api/v1` prefix. Send JSON and switch bearer tokens when changing roles. In Swagger UI use **Authorize** with the access token only. All registration and login passwords must have 12–128 characters.

1. As a customer, call `POST /auth/register` with `name`, `email` and `password`, then `POST /auth/login` with email and password. Public registration always creates a customer. Check `GET /auth/me`.
2. Call `POST /tickets` with `{"subject":"Delivery","description":"Help me track my order"}`. Save the returned ID. An optional `Idempotency-Key` header is scoped to the customer. Replaying the same submission returns 200 and its current details. Reusing that key for a different submission returns 409.
3. Log in as the administrator. Read `GET /tickets/{id}` and use its department ID in `POST /admin/agents` with the new agent's name, email and password. List teams using `GET /admin/departments`.
4. Log in as that agent. Claim with `POST /tickets/{id}/assign` and `{"agent_id":<your numeric ID>}`. Inspect the prediction. Confirm or correct with `POST /tickets/{id}/review` and `{"intent":"track_order"}`. Review is recorded once, separately from the original prediction. A correction does not retrain the model or silently move the ticket.
5. Call `POST /tickets/{id}/drafts` with `{"message":"Please check your shipping confirmation for a tracking link."}`. Approve with `POST /tickets/{id}/drafts/{draft_id}/approve`, optionally providing an edited message, or use `/reject`. Only approval writes a customer-visible staff message. This route creates a manual draft. [Policy drafts](RAG.md#api) use the same approval endpoints.
6. Call `POST /tickets/{id}/resolve` after reviewing the intent and all drafts. The latest message must be an approved staff reply. Switch back to the customer, read the ticket and submit `POST /tickets/{id}/feedback` with `{"rating":5,"comments":"Helpful"}`. One rating from 1 to 5 is accepted per resolved ticket.

### Permissions and state

| Role | Scope |
|---|---|
| Customer | Own non-archived tickets, public messages and feedback. Use `POST /tickets/{id}/messages` for follow-ups. No scores, drafts, internal reasons or reviews are returned. |
| Agent | Own department's unassigned and personally assigned tickets after processing. Agents claim only for themselves and must own a ticket to change it. May update priority, escalate, review and respond. |
| Admin | All non-archived tickets. Assign active agents in the correct department. Transfer by patching `department_id`. Soft-archive resolved tickets with `DELETE /tickets/{id}`. Manage accounts, departments and routing, and inspect model reports. |

- New tickets start open. Assignment moves open or escalated tickets into review. Escalation and transfers clear assignment. Resolution locks the conversation. Ticket writes use PostgreSQL row locks. Foreign or archived ticket IDs return 404.
- `GET /tickets` accepts `q` for subject search, `status`, `sort=newest|oldest`, `offset` and `limit` (1–100). Staff can filter by priority and reviewed or predicted intent. `GET /analytics/overview` and `GET /analytics/tickets` use the same visibility rules.
- Staff can inspect departments and routing. Administrators use `POST /admin/departments`, `PUT /admin/routing/{intent}`, `GET /admin/users` and `PATCH /admin/users/{id}` to change account activation. Reassign open work before disabling agents. Deactivation revokes active sessions.
- `POST /ai/predict` is staff-only. `GET /models`, `GET /models/{model_id}/metrics` and `GET /evaluation/results` are admin-only and return measured Phase 4 data.
- An administrator can `POST /tickets/{id}/retry` after inference failure or if an unassigned pending job has been interrupted for at least two minutes. The initial commit happens before prediction. There is no background queue.

### Decision policy and security

Only the description is classified. The temperature-scaled result uses the frozen 0.70 threshold. Truncation beyond 46 content tokens, low confidence and disabled routes go to Support for review. Sensitive predictions such as account deletion or password recovery escalate in the mapped department. Urgency keywords and sensitive cases can raise priority. See the [policy](../backend/app/analysis.py) and initial routing map in the migration. These are configurable routes and explicit heuristics. Sentiment is omitted because there is no separately validated support sentiment model.

High scores can still be wrong. In a manual check the pinned model labeled “Where is my order?” as `place_order` at about 0.93 confidence. Predictions never authorize an account change. Replies always require a human decision.

Passwords use Argon2id. Bearer access JWTs expire in 15 minutes and require an active server-side session. `POST /auth/refresh` accepts `refresh_token` in JSON, consumes the previous session and issues a new pair. Only a digest of the random seven-day refresh token is stored. `POST /auth/logout` revokes the current pair. No cookies or cross-origin access are enabled. Requests are limited to 32 KiB. Errors use `{"error":{"code":"..."}}`. Logs contain a request ID, route template, status and duration. Keep Uvicorn access logging off to avoid recording query strings.

Application responses include `X-Request-ID` and `Cache-Control: no-store`. Unexpected failures return `internal_error` and log only the exception type with the request ID. Each process permits two simultaneous Argon2 operations. A busy password worker returns 503 `auth_busy` with `Retry-After: 2`. The [Linux demo configuration](OPERATIONS.md) also applies rate limits at the HTTPS proxy and keeps all probes on loopback.

## Verification

For the complete run, use a separate PostgreSQL test database with permission to create schemas. Each test creates and removes its own random schema. The round-trip migration test downgrades only in that isolated schema. The initial migration downgrade removes the application tables and their data.

```sh
createdb support_test
export TEST_DATABASE_URL=postgresql+psycopg:///support_test
RUN_MODEL_TESTS=1 uv run --locked --extra neural pytest -q --tb=short
uv pip check
uvx ruff@0.17.7 check scripts ml tests backend
uvx ruff@0.17.7 format --check scripts ml tests backend
```

For an offline test run after dependency installation, omit both test variables. SQLite is used only for tests. It cannot verify PostgreSQL row locks.

```sh
uv sync --locked --python 3.12
uv run --offline --locked pytest -q -rs --tb=short
```

Phase 5A verification on Python 3.12.14, uv 0.13.9 and PostgreSQL 16.2 used an isolated local Unix socket with peer authentication. PostgreSQL came from the `pgserver==0.1.4` wheel unpacked outside the project. It is not an application dependency.

- **60 passed, none skipped** (including the local environment setup test) with PostgreSQL and the trusted local model. Concurrent refresh and claim tests each produced one success. The real checkpoint passed the complete workflow and sensitive, long-input and low-confidence checks.
- **51 passed, three skips** before the environment helper was added, in a clean copy without neural dependencies, model artifacts or PostgreSQL. One skip covers the neural test module. A first offline sync needed a missing dependency wheel. Normal locked sync installed it and the test run then worked offline.
- Both runs emitted nine existing Joblib/NumPy deprecation warnings. Dependency, formatting, lint and migration consistency checks passed. A loopback Uvicorn smoke check returned 200 for liveness, readiness, Swagger UI and OpenAPI and 401 for an anonymous queue request.

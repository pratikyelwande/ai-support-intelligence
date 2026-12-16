# AI-Powered Customer Support Automation & Ticket Intelligence

An e-commerce support platform in development for ticket classification, sentiment analysis, routing, retrieval-augmented response drafting and human review.

**Phase 5B** connects a [React customer portal and staff workspace](docs/WEB.md) to the [Phase 5A FastAPI and PostgreSQL backend](docs/BACKEND.md). Customers can track requests and give feedback. Staff can review intent predictions, route tickets and approve replies. Admins can manage users and compare four models. Retrieval-based drafting is a future milestone.

## Run the app on your PC

Install Git, [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer with npm, and PostgreSQL. Start PostgreSQL and create an empty database named `support` in pgAdmin or run `createdb support`. Your database user needs permission to create tables. The commands below work in PowerShell or a Unix shell. uv can install Python 3.12.

### Terminal 1 · API

The frontend branch includes the backend. Clone it once and run the following commands.

```sh
git clone --branch phase-5b-frontend https://github.com/pratikyelwande/ai-support-intelligence.git
cd ai-support-intelligence
uv run --no-project --python 3.12 python scripts/init_env.py
uv sync --locked --python 3.12
uv run --locked --env-file .env alembic upgrade head
uv run --locked --env-file .env python -m backend.create_admin
uv run --locked --env-file .env uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

**Your private file is `ai-support-intelligence/.env`**, beside `pyproject.toml`. The helper prompts for the local PostgreSQL username and password, writes `DATABASE_URL` and generates a new `JWT_SECRET`. Leave the username blank only for Unix peer authentication. The default host and port for password authentication are `localhost` and `5432`. Edit the file if necessary. Only the blank [template](.env.example) is tracked. Restrict access to your account. Never share this file or put credentials in the frontend. Each backend command loads it with `--env-file .env`. Shell variables take precedence.

Create your administrator once using the interactive prompts. Keep the API running. On later starts, run just the last command from the project root. Apply new migrations after updates.

### Terminal 2 · Web app

Start in the `ai-support-intelligence` folder.

```sh
cd frontend
npm ci
npm run dev
```

Open [the app](http://127.0.0.1:5173) and sign in as the administrator or create a customer account. The frontend needs no `.env`. Use `npm run dev` on subsequent starts and repeat `npm ci` after dependency changes.

**A fresh clone runs with manual triage.** Git excludes the dataset, database, trained checkpoint and tokenizer. Without the model, tickets go to Support and `/ready` returns 503. You can still [test the full manual workflow](docs/WEB.md#try-a-ticket). To enable automatic predictions, follow [the model restoration and neural startup instructions](docs/BACKEND.md#model-files-and-readiness). No training is required to use the web app.

## Phase 1 quick start

Run from the repository root with Python 3.12 and [uv](https://docs.astral.sh/uv/). The download script uses the Python standard library. The lockfile pins pytest and its dependencies for development.

```sh
# In Codex Cloud, use a writable cache and the system certificate store.
export UV_CACHE_DIR="$PWD/.cache/uv" UV_SYSTEM_CERTS=true
uv sync --locked --python 3.12
uv run --locked pytest -q
uv run --locked python scripts/acquire_bitext.py
```

Default tests run offline after dependency installation. The last command downloads the pinned CSV if absent or verifies the local copy. See the [Bitext acquisition guide](docs/DATASET.md) for license terms and verification results. Keep raw data out of Git.

## Start here
- [Use and test the React application](docs/WEB.md)
- [Run the API and verify the ticket workflow](docs/BACKEND.md)
- [Phase 2 split verification](docs/AI.md#phase-2-reproduction)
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

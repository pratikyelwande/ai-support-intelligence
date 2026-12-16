# Master development plan

## Objective and scope
Build an e-commerce customer support intelligence platform suitable for a mid-level AI engineering portfolio. Prioritize reproducible data science, real model comparison, deep learning and RAG over UI polish or infrastructure complexity. The simulated company provides policies, not access to real orders or payment systems. Customers submit and track tickets; support agents review predictions and drafts; administrators maintain policies and inspect model performance.

## Stack
| Layer | Planned technology |
|---|---|
| Data | Python, NumPy, Pandas, Matplotlib, Seaborn, Hugging Face Datasets |
| ML | scikit-learn, TF-IDF, Logistic Regression, Linear SVM, Joblib |
| DL | PyTorch, LSTM, Hugging Face Transformers, DistilBERT |
| RAG | Sentence Transformers, FAISS, configurable local Ollama or external LLM provider |
| API | FastAPI, Pydantic, Uvicorn, SQLAlchemy, Alembic, PostgreSQL |
| Auth | Argon2id, JWT access tokens, revocable refresh sessions, RBAC |
| UI | React, TypeScript, Vite, Tailwind, shadcn/ui, Lucide, Recharts, React Router, TanStack Query, React Hook Form, Zod |
| Tests | Pytest, Vitest, Playwright |
| Ops | Git, GitHub Actions, virtualenv, Linux, Nginx; MLflow optional |

Do not add Docker, Kubernetes, Redis, microservices or a complex agent framework initially. Node tooling for the React build is fine; the backend is Python only.

## Milestones and acceptance criteria
| Phase | Deliverable | Completion gate |
|---|---|---|
| 1 | Repository, dependency setup, acquisition script and dataset manifest | Reproducible download, schema/license validation, initial tests, documented run commands |
| 2 | EDA, data cleaning and group-aware splits | Class balance and leakage report; versioned split manifests; no train/test overlap of duplicate groups |
| 3 | TF-IDF Logistic Regression and Linear SVM | Reproducible scripts, validation metrics, error analysis, serialized pipelines |
| 4 | LSTM and fine-tuned DistilBERT | CPU smoke runs, training curves, comparison, calibrated confidence, final holdout evaluation once choices frozen |
| 5A | FastAPI inference and ticket workflow + PostgreSQL | Migrations, auth, permissions, CRUD, predictions, agent review, tests; minimal end-to-end workflow |
| 5B | React application | Customer portal, ticket queue, dashboard and real model metrics; accessibility and loading/error states |
| 6 | Knowledge base, FAISS, retrieval and LLM drafts | Grounded citations, no-evidence abstention, manual approval, offline RAG evaluation; knowledge manager and playground |
| 7 | Reliability, documentation and deployment | CI tests, latency measurements, security checks, reproducible demo, limitations and actual metrics |

Each phase is independently reviewable. Do not proceed without user approval. Additional UI screens and features can be deferred if necessary; never defer core model evaluation.

## Suggested repository layout (create only needed files)
```
README.md  PLAN.md  AGENTS.md  CODEX_PROMPT.md
pyproject.toml  .env.example  .gitignore
configs/  scripts/  notebooks/  data/{raw,processed}/
ml/{preprocessing,training,models,evaluation,inference}/
rag/{knowledge_base,ingestion,embeddings,retrieval,generation,evaluation}/
backend/app/{api,core,models,schemas,repositories,services,database}/
backend/alembic/
frontend/src/{components,pages,layouts,features,hooks,services,types,utils}/
artifacts/  tests/  docs/  .github/workflows/
```

## Deployment and operational plan
Use local PostgreSQL and a Python virtual environment during development; run Uvicorn and Vite locally. For a Linux demo deployment, serve compiled React assets and reverse-proxy FastAPI via Nginx with HTTPS. Use service supervision, environment-based secrets, database backups, restricted CORS, request size limits and bounded inference concurrency. Provide liveness/readiness endpoints. GitHub Actions should lint and run small deterministic tests without requiring model downloads or paid API calls. Full model training is a separate job. Document model and data versioning, rollback steps, resource requirements and FAISS index rebuild procedure.

## Final deliverables
- Working application demo and documented architecture; API/OpenAPI documentation and database schema.
- Reproducible data pipeline, four model comparisons, evaluation reports, training curves, known failure cases and model selection rationale.
- RAG evaluation dataset, source-grounded responses and human review workflow.
- Automated test results, deployment instructions and limitations.
- Résumé bullets describing only completed features and real measured results.

## Decisions and limitations
E-commerce, Bitext dataset, DistilBERT, FAISS and a modular monolith are initial choices, not fixed forever. Verify dataset licenses, labels and compute costs. Bitext is a synthetic/template-heavy dataset; external validity is limited. The sentiment, priority and business metrics require additional ground truth or explicit rules. See the [release report](docs/RELEASE.md) for implemented features, measured results and remaining limitations.

# Backend, database and architecture

For the implemented Phase 5A routes, access rules, model files and database setup, see the [backend guide](BACKEND.md). See the [web app](WEB.md) and [Phase 6 guide](RAG.md) for the React features, index consistency rules, draft storage and current retrieval API. The design below also includes planned features.

```mermaid
flowchart TD
  UI[React customer and staff portals] --> API[FastAPI routes]
  API --> S[Business services and authorization]
  S --> ML[Versioned model inference]
  S --> R[RAG retrieval and LLM drafting]
  S --> DB[(PostgreSQL)]
  R --> F[FAISS and chunk metadata]
  R --> DB
  ML --> DB
```

FastAPI modular monolith: routes -> Pydantic schemas -> services -> repositories/AI modules. SQLAlchemy sessions and Alembic migrations; transactions at service boundaries. Training is offline, not an HTTP handler. Load versioned models at startup, readiness fails if required artifacts are absent. Use bounded workers, timeouts and explicit failure states for blocking inference and LLM calls. Persist ticket before processing so failures do not lose messages. Start synchronously with bounded work; durable job queue only if justified. OpenAPI, pagination, filtering, sorting, structured errors and resource-level authorization.

## Roles and workflow
Customer: own tickets, messages and feedback. Agent: authorized/assigned tickets, review or edit AI draft, correct labels, escalate/resolve. Admin: users, departments, routing rules, documents and model metadata. Ticket statuses: open, in_review, escalated, resolved; enforce valid transitions. Drafts: pending, approved, rejected; never send pending drafts to customers. AI analysis records intent, sentiment, confidence, priority and reasons. Route via configured department map; low confidence, insufficient evidence or account-sensitive cases escalate. Public registration grants customer role only.

## API (prefix /api/v1 except health)
| Method | Route | Purpose |
|---|---|---|
| POST | /auth/register, /auth/login, /auth/refresh, /auth/logout | Authentication lifecycle |
| GET | /auth/me | Current user |
| POST, GET | /tickets | Create/list authorized tickets |
| GET, PATCH | /tickets/{id} | Read/update ticket |
| POST | /tickets/{id}/messages | Add message |
| POST | /tickets/{id}/assign, /resolve, /escalate, /feedback | Workflow (each suffix under ticket ID) |
| POST | /tickets/{id}/drafts/{draft_id}/approve or /reject | Review draft |
| POST | /ai/predict | Staff intent prediction |
| GET, POST | /knowledge | List/create documents |
| GET, PATCH, DELETE | /knowledge/{id} | Read/update/deactivate |
| POST | /knowledge/reindex | Authorized index rebuild |
| GET, POST | /knowledge/status, /knowledge/examples | Staff index status and admin sample policy import, respectively |
| POST | /ai/playground, /ai/respond | Staff preview or private ticket draft |
| GET | /analytics/overview, /analytics/tickets | Aggregated stats |
| GET | /models, /models/{id}/metrics, /evaluation/results | Model reports |
| GET | /health, /ready/core, /ready, /ready/rag (root) | [Process, database, classifier and policy readiness](OPERATIONS.md#check-the-running-service) |

Add admin user/department/routing endpoints as needed; maintain consistent route names and publish OpenAPI. /ai/respond returns a draft, not a sent customer message. Restrict model metadata and internal AI endpoints by role.

## PostgreSQL schema (proposed)
- users: id, name, email unique, password_hash, role, is_active, created_at, updated_at.
- refresh_sessions: id, user_id, token_hash, expiry, revoked_at.
- departments: id, name; routing_rules: intent, department_id, priority rule/config, enabled.
- tickets: id, customer_id, assigned_agent_id, department_id, subject, description, status, priority, category, created_at, updated_at, resolved_at.
- ticket_messages: id, ticket_id, author_id nullable for system messages, author_type, message, created_at.
- ai_predictions: id, ticket_id, model_version_id, predicted_intent, confidence, predicted_sentiment, inference_latency_ms, created_at.
- knowledge_documents: id, title, content, category, version, is_active, timestamps; preserve immutable historical versions for citations.
- knowledge_chunks: id, document_id/version, chunk_text, vector_reference, metadata, index_version.
- ai_responses: id, ticket_id, generated_response, final_response, model_version_id, retrieved_sources, approval_status, reviewer_id, timestamps.
- model_versions: id, model_name, model_type, version, artifact_path, dataset_version, evaluation_metrics, training_date, deployment_status.
- feedback: id, ticket_id, user_id, rating, corrected_intent, comments, created_at.

Use FK constraints, unique email and model/version, UTC timestamps, check constraints, appropriate deletion policy and indexes on customer/status/assignment/time and foreign keys. Maintain source/index version consistency. Never persist secrets in source. Use Argon2id, short-lived access JWTs, revocable rotating refresh sessions, secure HttpOnly cookies if cookie-based plus CSRF protection, HTTPS and restricted CORS. Protect uploads and limit request sizes; avoid PII in logs and external LLM requests. No live payment or order access in this project.

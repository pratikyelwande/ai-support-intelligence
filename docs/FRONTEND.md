# Frontend specification

See [the web app](WEB.md) and [Phase 6 policy tools](RAG.md) for available screens and [local setup](../README.md#run-the-app-on-your-pc) to run them. The specification below also covers planned features.

React + TypeScript + Vite, Tailwind CSS, shadcn/ui, Lucide React, Recharts, React Router, TanStack Query, React Hook Form and Zod. Responsive enterprise SaaS design, accessible light/dark themes, collapsible sidebar, consistent typography, keyboard navigation, contrast, skeletons, empty states, toasts, error recovery and validated forms. Use typed API client and server state caching/invalidation, not Redux by default. Never rely on client route guards for server authorization.

| Screen | Role and behavior |
|---|---|
| Authentication | Login, customer registration, validation, session handling, role navigation |
| Dashboard | Staff/admin: ticket counts/trends, resolution and escalation, response times, sentiment/intent distribution, draft acceptance; real denominators and empty states |
| Customer portal | Submit subject/description, view own ticket history and status, approved replies, feedback |
| Ticket management | Staff: searchable paginated queue, filters for status/priority/intent/sentiment, assign agent, detail panel, confidence and reasoning, cited drafts, approve/edit/reject/escalate/resolve |
| Model evaluation | Admin/developer: LR, SVM, LSTM, DistilBERT comparisons, real F1/accuracy/per-class metrics, confusion matrices, loss curves, latency, size, calibration, errors and version metadata |
| Knowledge manager | Admin: CRUD/version documents, chunks, indexing state, reindex and errors |
| RAG playground | Authorized staff: query, retrieved chunks/scores/source IDs, response draft, latency, abstention tests |
| Administration | Admin: users, departments, routing and escalation thresholds, model configuration |

Build vertical slices: login + ticket submission/list/details first; staff review next; dashboard/model evaluation next; RAG manager/playground only after working RAG. Avoid mock metrics in production; clearly label any design fixtures. Handle API failure, expired sessions, duplicate submits, pagination and concurrent edits. Use Vitest for components and Playwright for customer-to-agent ticket lifecycle; test accessibility and narrow screens.

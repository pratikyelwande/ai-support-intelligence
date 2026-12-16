# Support Intelligence web app

Use the [local setup guide](../README.md#run-the-app-on-your-pc) to start PostgreSQL, FastAPI and Vite. Sign in at [127.0.0.1:5173](http://127.0.0.1:5173). This is a local development setup.

## Try a ticket

1. Register a customer with a test email. Under **My tickets**, choose **New ticket**, enter a subject and use “Help me track my order” as the description. Submit and open the ticket.
2. In another browser profile, sign in with the administrator created by `python -m backend.create_admin`. Open **Ticket queue** and check the ticket's department. On a fresh clone it should be **Support**. With the verified model and default routing it should be **Orders**.
3. In **Team & routing**, add an agent in that department. Use a third browser profile or sign out of the administrator account and sign in as the agent.
4. Search for the subject, open the ticket and choose **Assign to me**. Check the customer's request. Choose or confirm **Track order**. The review is recorded once, so correct any wrong suggestion before confirming.
5. Write a reply and choose **Save draft**. Refresh the customer tab to confirm the draft is private. Edit the draft as needed, choose **Approve & send**, then **Resolve ticket**. The customer can now read the reply and submit a rating. A rejected draft stays private.

Use synthetic details. The app does not query an actual order system. Never claim that an order has shipped or a refund has been made based on an intent prediction.

## Application behavior

- Customers see their own requests, statuses, follow-ups, approved replies and feedback. Retrying a new ticket from the same open form reuses an idempotency key. After closing or reloading the form, check the queue before resubmitting.
- The staff queue supports search, status, priority, intent, sort order and pagination. Returning from a ticket restores the filters. Agents claim eligible tickets and can change priority or escalate. Admins can assign or transfer work, retry eligible failed analyses, add departments and agents, change routing and disable or re-enable accounts.
- **Overview** shows visible ticket counts and shares by status, plus up to seven frequent intents. Counts combine priorities. The server uses the reviewed intent where available, then the prediction. Tickets without either label appear as unclassified. The dashboard and open ticket views refresh every 30 seconds while active. The two dashboard requests can capture slightly different moments during updates.
- **Model evaluation** shows the [frozen Phase 4 comparison](AI.md#phase-4-full-comparison) from the API. It uses holdout classification and calibration metrics and the validation report for threshold, CPU latency, file size and available learning curves. The selected model is identified by validation macro F1. These measurements remain available when the local model is offline. Use [readiness](http://127.0.0.1:8000/ready) to check live inference.
- Staff can write replies or [request cited policy drafts](RAG.md). The **Playground** is for agents and admins. **Knowledge base** is admin-only. Every reply needs human approval. Sentiment, response-time trends and draft acceptance rates are still planned. The [frontend specification](FRONTEND.md) covers the longer-term design.

## Environment and sessions

Vite forwards `/api` to `http://127.0.0.1:8000`. If that port is occupied, change the Uvicorn port and set `SUPPORT_API_ORIGIN` in the shell that launches Vite, then restart Vite. For port 8757, use `$env:SUPPORT_API_ORIGIN = "http://127.0.0.1:8757"` in PowerShell or `export SUPPORT_API_ORIGIN=http://127.0.0.1:8757` in a Unix shell. Use a trusted local API because it receives login requests. Keep `DATABASE_URL` and `JWT_SECRET` in the private repository-root `.env`. Never put secrets in `VITE_*` variables, which can be exposed to the browser.

The TypeScript client uses tab-scoped `sessionStorage` for bearer tokens. It shares a refresh request between concurrent callers, retries once after renewal and clears the TanStack Query cache when the session changes. Sign out to revoke the server session. Closing a tab alone does not revoke it. JavaScript running on the page can read session storage, so a script injection could expose tokens. Assess browser security, session storage, HTTPS and [API protections](BACKEND.md#decision-policy-and-security) before any public use. The server enforces permissions on every resource.

## Verification

From `frontend/` with Node.js 22.12 or newer, run the following commands.

```sh
npm ci
npm test
npm run build
npm audit
npx prettier --check src tests vite.config.ts playwright.config.ts index.html package.json tsconfig.json
npx playwright install chromium
npm run e2e
```

Playwright starts Vite on port 5176. You can supply `CHROMIUM_PATH` for an existing Chromium executable in place of downloading one. The entry test requires no API. The full workflow creates users, tickets and feedback, so run it against a **disposable database** with fresh migrations and default routing. Start the API against that database, create a test administrator and set the following environment variables privately in the Playwright shell before running `npm run e2e`.

| Variable | Use |
| --- | --- |
| `E2E_ADMIN_EMAIL` and `E2E_ADMIN_PASSWORD` | Isolated administrator credentials. Without both, the workflow test skips. |
| `E2E_RAG` | Set to `1` with the local RAG models enabled and a disposable library to test indexing, the playground, citations, rejection and approval. |
| `E2E_MANUAL` | Set to `1` for a fresh clone without model weights. Leave unset for the verified model. |
| `SUPPORT_API_ORIGIN` | Optional API address if the port differs from 8000. |
| `REUSE_VITE` | Set to `1` only when an existing local Vite server on port 5176 already targets the disposable API. |

For a compiled build check, run `npx vite preview --host 127.0.0.1 --port 5176 --strictPort` after the build, with the test API origin set in that shell. Set `REUSE_VITE=1` in the Playwright shell. Discard the test database and temporary credentials after testing.

### Phase 5B results

For current runs, see [Phase 6 verification](RAG.md#verification).

Verified on Linux with Node.js 24.22.3, npm 11.19.1, Chromium 156, Python 3.12 and PostgreSQL 16.2. The tests used dedicated local PostgreSQL storage. The default API port was occupied, so the browser checks used ports 8756 and 8757 via `SUPPORT_API_ORIGIN`.

| Check | Result |
| --- | --- |
| Clean checkout and private setup | `scripts/init_env.py` created a mode 0600 file. The base locked sync, migration, `alembic check` and administrator creation succeeded. |
| [Python suites](BACKEND.md#verification) | 60 passed with PostgreSQL and the selected model. The clean base install had 52 passes and three expected skips for the neural module, model and PostgreSQL locking. Both runs emitted nine Joblib/NumPy deprecation warnings. |
| Frontend verification | Clean npm install, four Vitest tests, strict TypeScript, Vite production build and Prettier checks passed. npm audit reported zero known vulnerabilities. |
| Chromium, manual mode | Both tests passed on the development server and again on the compiled build. Liveness returned 200 and readiness returned 503 for the missing model. |
| Chromium, selected model | Both tests passed on the development server and again on the compiled build. Liveness and readiness returned 200. |

Browser tests covered login validation, theme switching, customer registration, restricted navigation, model metrics, agent creation, search, assignment, intent review, draft privacy, approval, resolution, feedback and sign-out. The checks include phone-sized screens and automated axe scans on selected views. These checks do not certify full accessibility or support for all browsers.

The first browser run exposed an axe browser-context issue and insufficient toast contrast. Dedicated contexts and the standard toast palette fixed those failures. Separating React into a cached bundle removed the initial bundle size warning. Vite still strips two misplaced optimization comments in Zod. npm 11 warned about esbuild's install script. Neither warning blocked the clean build.

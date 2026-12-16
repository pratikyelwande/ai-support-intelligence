import { QueryClient, useQuery } from "@tanstack/react-query";

export type User = {
  id: number;
  role: "customer" | "admin" | "agent";
  name: string;
  email: string;
  department_id: number | null;
  is_active: boolean;
};
export type Department = { id: number; name: string };
export type Rule = { intent: string; department_id: number; enabled: boolean };
export const statuses = ["open", "in_review", "escalated", "resolved"] as const;
export type Status = (typeof statuses)[number];
export type Item = {
  id: number;
  subject: string;
  created_at: string;
  updated_at: string;
  status: Status;
  resolved_at: string | null;
  department_id?: number;
  assigned_agent_id?: number | null;
  priority?: string;
  analysis?: string;
  reason?: string | null;
};
export type Hit = {
  source: string;
  title: string;
  text: string;
  score: number;
};
export type Answer = {
  draft: string | null;
  citation: string | null;
  reason: string | null;
  hits: Hit[];
  latency_ms: number;
  model: string;
  index_id: string;
};
export type Draft = {
  id: number;
  body: string;
  status: string;
  evidence?: { citation: Hit; model: string; index_id: string } | null;
};
export type Ticket = Item & {
  description: string;
  messages: {
    id: number;
    message: string;
    sender: string;
    created_at: string;
  }[];
  feedback: { rating: number; comments: string | null } | null;
  prediction?: {
    intent: string;
    confidence: number;
    model_version: string;
  } | null;
  review?: { intent: string } | null;
  drafts?: Draft[];
};
type Tokens = { access_token: string; refresh_token: string };
export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 10000 } },
});
export const human = (text: string) =>
  text.replaceAll("_", " ").replace(/^./, (s) => s.toUpperCase());
export const percent = (value: number) => (value * 100).toFixed(2) + "%";
export const date = (value: string) =>
  new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
const errors: Record<string, string> = {
  auth_busy: "Sign-in is busy. Wait a few seconds and try again.",
  rate_limited: "Too many requests. Wait a moment before trying again.",
  internal_error:
    "The service could not finish this request. Check your changes before retrying.",
  rag_unavailable:
    "Policy search is unavailable. Check the local models or write a reply manually.",
  rag_busy: "Another search or rebuild is running. Try again shortly.",
  knowledge_changed:
    "The library changed. Reload the latest version and try again.",
  knowledge_limit:
    "The library is too large. Shorten or deactivate policies before indexing.",
  knowledge_not_empty: "Sample policies can only be added to an empty library.",
  invalid_policy:
    "Check the title and content. Split long paragraphs and remove control characters.",
  knowledge_empty: "There are no active policies to search.",
  reindex_required: "Ask an administrator to rebuild the policy index.",
  draft_pending: "Approve or reject the existing policy draft first.",
  already_answered: "The latest message is already a staff reply.",
  draft_outdated:
    "The conversation or policy has changed. Reject the outdated draft and review again.",
  invalid_credentials: "Check your email and password, then try again.",
  conflict:
    "There’s already a record for this request. Check the current details.",
  invalid_request: "Check the required fields and their lengths.",
  invalid_assignee: "Select an active agent from this department.",
  ticket_not_found: "This ticket is unavailable or has been reassigned.",
  review_and_reply_required:
    "Review the intent, decide on all drafts and approve a final reply first.",
  ticket_locked: "This ticket is already resolved or is still processing.",
  already_reviewed: "Another review has already been recorded.",
  reassign_open_tickets: "Reassign open tickets before disabling this agent.",
  request_too_large: "This request is too large. Shorten your message.",
  database_unavailable: "The database is unavailable. Retry in a moment.",
  idempotency_conflict:
    "This request was submitted earlier. Check your tickets before resubmitting.",
};
export class ApiError extends Error {
  constructor(
    public status: number,
    code: string,
  ) {
    super(
      errors[code] ??
        (status === 403
          ? "You don’t have permission for this action."
          : status === 409
            ? "This record changed. Refresh it before trying again."
            : "Could not complete the request. Please try again."),
    );
  }
}
const key = "support.session";
let epoch = 0;
let rotation: Promise<void> | undefined;
const listeners = new Set<() => void>();
export function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}
export function session() {
  return sessionStorage.getItem(key) !== null;
}
function tokens(): Tokens | null {
  return JSON.parse(sessionStorage.getItem(key) ?? "null");
}
function changeSession(pair?: Tokens) {
  epoch++;
  rotation = undefined;
  cache.clear();
  if (pair) sessionStorage.setItem(key, JSON.stringify(pair));
  else sessionStorage.removeItem(key);
  listeners.forEach((fn) => fn());
}
async function send<T>(
  path: string,
  method: string,
  data?: unknown,
  token?: string,
  idempotency?: string,
): Promise<T> {
  const headers = new Headers();
  if (token) headers.set("Authorization", "Bearer " + token);
  if (data !== undefined) headers.set("Content-Type", "application/json");
  if (idempotency) headers.set("Idempotency-Key", idempotency);
  let response: Response;
  try {
    response = await fetch("/api/v1" + path, {
      method,
      headers,
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(20000),
      credentials: "omit",
      redirect: "error",
    });
  } catch {
    throw new Error(
      "Cannot reach the support service. Check your connection and retry.",
    );
  }
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    throw new ApiError(response.status, failure?.error?.code);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
export async function login(email: string, password: string, name?: string) {
  if (name) await send("/auth/register", "POST", { name, email, password });
  const pair = await send<Tokens>("/auth/login", "POST", { email, password });
  changeSession(pair);
}
// Share one refresh across parallel requests. Late responses cannot revive a signed-out session.
async function renew(previous: Tokens, version: number) {
  try {
    const pair = await send<Tokens>("/auth/refresh", "POST", {
      refresh_token: previous.refresh_token,
    });
    if (epoch === version) sessionStorage.setItem(key, JSON.stringify(pair));
  } catch (error) {
    if (epoch === version && error instanceof ApiError && error.status === 401)
      changeSession();
    throw error;
  } finally {
    if (epoch === version) rotation = undefined;
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
  idempotency?: string,
): Promise<T> {
  const version = epoch;
  const pair = tokens();
  if (!pair) throw new Error("Please sign in.");
  try {
    return await send<T>(path, method, data, pair.access_token, idempotency);
  } catch (error) {
    if (
      !(error instanceof ApiError) ||
      error.status !== 401 ||
      version !== epoch
    )
      throw error;
    if (tokens()?.access_token === pair.access_token) {
      rotation ??= renew(pair, version);
      await rotation;
    }
    if (version !== epoch) throw error;
    return send<T>(path, method, data, tokens()?.access_token, idempotency);
  }
}
export async function logout() {
  try {
    await api("/auth/logout", "POST");
  } finally {
    changeSession();
  }
}
export function useResource<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path),
    enabled,
    refetchInterval:
      path.startsWith("/tickets") ||
      path.startsWith("/analytics") ||
      path === "/knowledge/status"
        ? 30000
        : false,
  });
}

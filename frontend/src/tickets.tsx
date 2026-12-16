import { useRef, useState, type FormEvent } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  MessageSquare,
  Plus,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  api,
  ApiError,
  cache,
  date,
  human,
  percent,
  statuses,
  useResource,
  type Ticket,
  type Item,
  type User,
  type Rule,
  type Department,
  type Draft,
} from "./api";
import { Source, Suggest } from "./evidence";
import { Badge, Button, Empty, Failure, Loading, Modal, PageTitle } from "./ui";

export function Queue({ user }: { user: User }) {
  const staff = user.role !== "customer";
  const [creating, setCreating] = useState(false);
  const [params, setParams] = useSearchParams();
  const rules = useResource<Rule[]>("/admin/routing", staff);
  const page = Math.max(1, Math.floor(Number(params.get("page")) || 1));
  const query = new URLSearchParams({
    limit: "13",
    offset: String((page - 1) * 12),
  });
  for (const k of [
    "q",
    "status",
    "sort",
    ...(staff ? ["priority", "intent"] : []),
  ])
    if (params.get(k)) query.set(k, params.get(k)!);
  const tickets = useResource<Item[]>("/tickets?" + query);
  function filter(k: string, v: string) {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    if (k !== "page") next.delete("page");
    setParams(next);
  }
  const select = (key: string, label: string, values: string[]) => (
    <select
      aria-label={key}
      value={params.get(key) || ""}
      onChange={(e) => filter(key, e.target.value)}
    >
      <option value="">{label}</option>
      {values.map((v) => (
        <option value={v} key={v}>
          {human(v)}
        </option>
      ))}
    </select>
  );
  const filtered = ["q", "status", "priority", "intent"].some((key) =>
    params.has(key),
  );
  return (
    <>
      <PageTitle
        title={staff ? "Ticket queue" : "My tickets"}
        subtitle={
          staff
            ? "Review, assign and respond to support requests."
            : "Follow your requests and continue conversations."
        }
        action={
          !staff && (
            <Button onClick={() => setCreating(true)}>
              <Plus size={18} />
              New ticket
            </Button>
          )
        }
      />
      <section className="card">
        <div className="toolbar">
          <form
            className="search"
            key={params.get("q")}
            onSubmit={(e) => {
              e.preventDefault();
              filter(
                "q",
                String(new FormData(e.currentTarget).get("q")).trim(),
              );
            }}
          >
            <Search size={17} />
            <input
              aria-label="Search tickets"
              name="q"
              type="search"
              placeholder="Search by subject"
              maxLength={100}
              defaultValue={params.get("q") || ""}
              onChange={(e) => {
                if (!e.target.value) filter("q", "");
              }}
            />
          </form>
          {rules.error && <Failure error={rules.error} retry={rules.refetch} />}
          {select("status", "All statuses", [...statuses])}
          {staff && select("priority", "All priorities", ["normal", "high"])}
          {staff &&
            select(
              "intent",
              "All intents",
              rules.data?.map((r) => r.intent) || [],
            )}
          {select("sort", "Newest first", ["oldest"])}
          {filtered && (
            <button className="text-link" onClick={() => setParams({})}>
              Clear
            </button>
          )}
        </div>
        {tickets.error ? (
          <Failure error={tickets.error} retry={tickets.refetch} />
        ) : !tickets.data ? (
          <Loading />
        ) : !tickets.data.length ? (
          <Empty
            title={
              filtered || page > 1
                ? "No matching tickets"
                : staff
                  ? "Queue is clear"
                  : "No tickets yet"
            }
          >
            {filtered || page > 1
              ? "Try another filter or go back a page."
              : staff
                ? "New requests will appear here."
                : "Create a ticket to get help from the support team."}
          </Empty>
        ) : (
          tickets.data.slice(0, 12).map((row) => (
            <Link
              className="ticket-row"
              key={row.id}
              to={"/tickets/" + row.id}
              state={{ from: params.toString() }}
            >
              <div className="tile">
                <MessageSquare size={19} />
              </div>
              <div className="min-w-0 flex-1">
                <strong>{row.subject}</strong>
                <div className="muted meta">
                  #{row.id} · {date(row.updated_at)}
                  {staff &&
                    " · " +
                      (row.assigned_agent_id === user.id
                        ? "Assigned to me"
                        : row.assigned_agent_id
                          ? "Agent #" + row.assigned_agent_id
                          : "Unassigned")}
                </div>
              </div>
              {row.priority === "high" && <span className="high">High</span>}
              <Badge status={row.status} />
              <ChevronRight className="muted" size={17} />
            </Link>
          ))
        )}
        {(page > 1 || tickets.data?.length === 13) && (
          <div className="pagination">
            <Button
              variant="outline"
              disabled={page <= 1}
              onClick={() => filter("page", String(page - 1))}
            >
              <ArrowLeft />
              Previous
            </Button>
            Page {page}
            <Button
              variant="outline"
              disabled={tickets.data?.length !== 13}
              onClick={() => filter("page", String(page + 1))}
            >
              Next
              <ArrowRight />
            </Button>
          </div>
        )}
      </section>
      {creating && <Create close={() => setCreating(false)} />}
    </>
  );
}
function Create({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const key = useRef(crypto.randomUUID());
  const request = useMutation({
    mutationFn: (data: object) =>
      api<Item>("/tickets", "POST", data, key.current),
    onSuccess: (data) => {
      cache.invalidateQueries();
      toast.success("Ticket submitted");
      navigate("/tickets/" + data.id);
    },
  });
  return (
    <Modal
      title="New ticket"
      description="Describe what happened. Leave out passwords and payment details."
      close={() => {
        if (!request.isPending) close();
      }}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          request.mutate(Object.fromEntries(new FormData(e.currentTarget)));
        }}
      >
        <label>
          Subject
          <input
            name="subject"
            maxLength={200}
            required
            placeholder="What do you need help with?"
          />
        </label>
        <label>
          Description
          <textarea
            name="description"
            required
            maxLength={4000}
            rows={6}
            placeholder="Include relevant details so we can help."
          />
        </label>
        {request.error && <Failure error={request.error} />}
        <div className="actions">
          <Button
            type="button"
            variant="ghost"
            onClick={close}
            disabled={request.isPending}
          >
            Cancel
          </Button>
          <Button disabled={request.isPending}>
            Submit ticket
            <ArrowRight />
          </Button>
        </div>
      </form>
    </Modal>
  );
}

type Action = (
  path: string,
  data?: unknown,
  method?: string,
  done?: () => void,
) => void;
function ReplyForm({ run, staff }: { run: Action; staff: boolean }) {
  const [message, set] = useState("");
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        run(staff ? "drafts" : "messages", { message }, "POST", () => set(""));
      }}
    >
      <label>
        {staff ? "Draft a reply" : "Follow up"}
        <textarea
          placeholder={
            staff ? "Write a response for approval…" : "Add a message…"
          }
          value={message}
          onChange={(e) => set(e.target.value)}
          required
          maxLength={4000}
          rows={4}
        />
      </label>
      <div className="actions">
        <Button disabled={!message.trim()}>
          <Send />
          {staff ? "Save draft" : "Send message"}
        </Button>
      </div>
    </form>
  );
}
function ReviewDraft({ draft, run }: { draft: Draft; run: Action }) {
  const [message, set] = useState(draft.body);
  return (
    <div className="stack callout">
      {draft.evidence && (
        <>
          <strong>Policy draft · {draft.evidence.model}</strong>
          <p>
            Check the policy and edit the reply before sending. The source is
            visible only to staff.
          </p>
          <Source hit={draft.evidence.citation} selected />
        </>
      )}
      <label>
        Pending draft #{draft.id}
        <textarea
          value={message}
          onChange={(e) => set(e.target.value)}
          maxLength={4000}
          rows={4}
        />
      </label>
      <div className="actions">
        <Button
          variant="warn"
          onClick={() => run("drafts/" + draft.id + "/reject")}
        >
          Reject
        </Button>
        <Button
          disabled={!message.trim()}
          onClick={() => run("drafts/" + draft.id + "/approve", { message })}
        >
          Approve &amp; send
        </Button>
      </div>
    </div>
  );
}
function Feedback({ run }: { run: Action }) {
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        run("feedback", {
          rating: Number(data.get("rating")),
          comments: String(data.get("comments")).trim() || null,
        });
      }}
    >
      <h2>How did we do?</h2>
      <label>
        Rating
        <select name="rating" required defaultValue="">
          <option value="">Choose a rating</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option value={n} key={n}>
              {n} / 5
            </option>
          ))}
        </select>
      </label>
      <label>
        Comments (optional)
        <textarea name="comments" maxLength={4000} />
      </label>
      <Button>Submit feedback</Button>
    </form>
  );
}

// The admin directory mixes customers with staff. Read all pages so later hires can be assigned.
async function activeAgents(signal: AbortSignal) {
  const agents: User[] = [];
  for (let offset = 0; ; offset += 100) {
    signal.throwIfAborted();
    const rows = await api<User[]>("/admin/users?limit=100&offset=" + offset);
    agents.push(...rows.filter((a) => a.role === "agent" && a.is_active));
    if (rows.length < 100) return agents;
  }
}
function StaffPanel({
  ticket: t,
  run,
  user,
}: {
  ticket: Ticket;
  run: Action;
  user: User;
}) {
  const admin = user.role === "admin";
  const departments = useResource<Department[]>("/admin/departments");
  const rules = useResource<Rule[]>("/admin/routing");
  const agents = useQuery({
    queryKey: ["activeAgents"],
    queryFn: ({ signal }) => activeAgents(signal),
    enabled: admin && t.status !== "resolved" && t.analysis !== "pending",
  });
  const team = departments.data?.find((d) => d.id === t.department_id);
  const prediction = t.prediction;
  const locked = t.status === "resolved" || t.analysis === "pending";
  const active = t.status === "in_review";
  const collect = (e: FormEvent<HTMLFormElement>, key: string) => {
    e.preventDefault();
    return String(new FormData(e.currentTarget).get(key));
  };
  return (
    <aside className="stack">
      <div className="card panel stack">
        <h2 className="flex gap-2 items-center">
          <Sparkles size={19} />
          Intent review
        </h2>
        {prediction ? (
          <>
            <div className="callout">
              <strong>{human(prediction.intent)}</strong>
              <p className="meta">
                {percent(prediction.confidence)} confidence ·{" "}
                {prediction.model_version}
              </p>
            </div>
            <p className="muted">
              Check the suggestion against the customer’s message before
              confirming.
            </p>
          </>
        ) : (
          <p className="muted">
            {t.analysis === "pending"
              ? "Analyzing request…"
              : "Prediction unavailable. Review this ticket manually."}
          </p>
        )}
        {t.reason && <p>Routing reason · {human(t.reason)}</p>}
        {admin &&
          (t.analysis === "failed" || t.analysis === "pending") &&
          !t.assigned_agent_id && (
            <Button variant="outline" onClick={() => run("retry")}>
              Retry analysis
            </Button>
          )}
        {t.review ? (
          <p className="success">
            <ShieldCheck size={18} /> Reviewed · {human(t.review.intent)}
          </p>
        ) : active && rules.data ? (
          <form
            className="stack"
            onSubmit={(e) => run("review", { intent: collect(e, "intent") })}
          >
            <label>
              Reviewed intent
              <select
                name="intent"
                defaultValue={prediction?.intent || ""}
                required
              >
                <option value="">Select intent</option>
                {rules.data.map((r) => (
                  <option key={r.intent} value={r.intent}>
                    {human(r.intent)}
                  </option>
                ))}
              </select>
            </label>
            <Button>Confirm intent</Button>
          </form>
        ) : rules.error ? (
          <Failure error={rules.error} retry={rules.refetch} />
        ) : (
          !active && (
            <p className="muted">Assign this ticket to begin review.</p>
          )
        )}
      </div>
      <div className="card panel stack">
        <h2>Assignment</h2>
        <p>
          {team?.name || "Department #" + t.department_id} ·{" "}
          {t.assigned_agent_id === user.id
            ? "Assigned to you"
            : t.assigned_agent_id
              ? "Agent #" + t.assigned_agent_id
              : "Unassigned"}
        </p>
        {!locked &&
          (!admin && !t.assigned_agent_id ? (
            <Button onClick={() => run("assign", { agent_id: user.id })}>
              Assign to me
            </Button>
          ) : (
            admin && (
              <>
                {agents.error && (
                  <Failure error={agents.error} retry={agents.refetch} />
                )}
                <form
                  className="stack"
                  onSubmit={(e) =>
                    run("assign", { agent_id: Number(collect(e, "agent")) })
                  }
                >
                  <label>
                    Agent
                    <select
                      required
                      name="agent"
                      key={String(t.assigned_agent_id) + !!agents.data}
                      defaultValue={t.assigned_agent_id || ""}
                    >
                      <option value="">
                        {agents.data?.some(
                          (a) => a.department_id === t.department_id,
                        )
                          ? "Choose an agent"
                          : agents.data
                            ? "No active agents in this department"
                            : "Loading agents…"}
                      </option>
                      {agents.data
                        ?.filter((a) => a.department_id === t.department_id)
                        .map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <Button>Assign ticket</Button>
                </form>
                {departments.error && (
                  <Failure
                    error={departments.error}
                    retry={departments.refetch}
                  />
                )}
                <form
                  className="stack"
                  onSubmit={(e) =>
                    run(
                      "",
                      { department_id: Number(collect(e, "department")) },
                      "PATCH",
                    )
                  }
                >
                  <label>
                    Transfer to
                    <select
                      name="department"
                      required
                      key={t.department_id}
                      defaultValue=""
                    >
                      <option value="">Select a department</option>
                      {departments.data
                        ?.filter((d) => d.id !== t.department_id)
                        .map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <Button variant="outline">Transfer ticket</Button>
                </form>
              </>
            )
          ))}
        {!locked && (admin || active) && (
          <>
            <label>
              Priority
              <select
                value={t.priority}
                onChange={(e) => run("", { priority: e.target.value }, "PATCH")}
              >
                <option value="normal">Normal</option>
                <option value="high">High</option>
              </select>
            </label>
            {t.status !== "escalated" && (
              <Button variant="warn" onClick={() => run("escalate")}>
                Escalate ticket
              </Button>
            )}
            {active && (
              <Button
                disabled={
                  !t.review ||
                  t.messages.at(-1)?.sender !== "staff" ||
                  t.drafts?.some((d) => d.status === "pending")
                }
                onClick={() => run("resolve")}
              >
                Resolve ticket
              </Button>
            )}
            {active && (
              <p className="muted meta">
                Confirm intent, decide on every draft and send a final approved
                reply to resolve.
              </p>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

export function Detail({ user }: { user: User }) {
  const { id } = useParams();
  return <TicketPage key={id} id={Number(id)} user={user} />;
}
function TicketPage({ id, user }: { id: number; user: User }) {
  const { state } = useLocation();
  const back = state?.from
    ? "/tickets?" + new URLSearchParams(state.from)
    : "/tickets";
  const path = "/tickets/" + id;
  const query = useResource<Ticket>(path);
  const staff = user.role !== "customer";
  const action = useMutation({
    mutationFn: ({
      suffix,
      data,
      method,
    }: {
      suffix: string;
      data: unknown;
      method: string;
    }) => api(path + (suffix ? "/" + suffix : ""), method, data),
    onSuccess: () => toast.success("Ticket updated"),
    onError: (e) => toast.error(e.message),
    onSettled: () => cache.invalidateQueries(),
  });
  const run: Action = (suffix, data, method = "POST", done) =>
    action.mutate({ suffix, data, method }, { onSuccess: done });
  const t = query.data;
  return (
    <>
      <Link to={back} className="back">
        <ArrowLeft size={16} />
        All tickets
      </Link>
      {query.error ? (
        <Failure error={query.error} retry={query.refetch} />
      ) : !t ? (
        <Loading />
      ) : (
        <>
          <PageTitle
            title={t.subject}
            subtitle={"Ticket #" + t.id + " · " + date(t.created_at)}
            action={<Badge status={t.status} />}
          />
          <fieldset className="min-w-0" disabled={action.isPending}>
            {action.error &&
              !(
                action.error instanceof ApiError && action.error.status === 404
              ) && <Failure error={action.error} />}
            <div className={staff ? "detail-layout" : "mx-auto max-w-3xl"}>
              <div className="card panel stack self-start">
                <h2>Conversation</h2>
                <div className="message">
                  <strong>{staff ? "Customer" : "You"}</strong>
                  <p>{t.description}</p>
                </div>
                {t.messages.map((m) => (
                  <div key={m.id} className={"message " + m.sender}>
                    <strong>
                      {m.sender === "staff"
                        ? "Support team"
                        : staff
                          ? "Customer"
                          : "You"}
                    </strong>{" "}
                    <span className="meta muted">{date(m.created_at)}</span>
                    <p>{m.message}</p>
                  </div>
                ))}
                {staff &&
                  t.status === "in_review" &&
                  t.drafts
                    ?.filter((d) => d.status === "pending")
                    .map((d) => <ReviewDraft key={d.id} draft={d} run={run} />)}
                {staff &&
                  t.status === "in_review" &&
                  t.messages.at(-1)?.sender !== "staff" &&
                  !t.drafts?.some(
                    (d) => d.evidence && d.status === "pending",
                  ) && <Suggest id={id} />}
                {t.status !== "resolved" &&
                  (!staff || t.status === "in_review") && (
                    <ReplyForm run={run} staff={staff} />
                  )}
                {t.feedback ? (
                  <div className="callout">
                    <strong>Feedback · {t.feedback.rating}/5</strong>
                    <p>{t.feedback.comments}</p>
                  </div>
                ) : (
                  !staff && t.status === "resolved" && <Feedback run={run} />
                )}
              </div>
              {staff && <StaffPanel user={user} ticket={t} run={run} />}
            </div>
          </fieldset>
        </>
      )}
    </>
  );
}

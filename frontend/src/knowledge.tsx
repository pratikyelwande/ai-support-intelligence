import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { BookPlus, LibraryBig, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";
import { api, cache, date, useResource, type Answer } from "./api";
import { Button, Empty, Failure, Loading, Modal, PageTitle } from "./ui";
import {
  abstention,
  availability,
  Source,
  type LibraryState,
} from "./evidence";

type Row = {
  id: number;
  title: string;
  category: string;
  version: number;
  active: boolean;
  updated_at: string;
};
type DocumentData = Row & {
  content: string;
  chunks: { source: string; text: string }[];
  created_at: string;
};
type Change = { path: string; method: string; body?: object };
function Status({ info }: { info: LibraryState }) {
  const issue = availability(info);
  return (
    <div className="stack">
      <div className="flex flex-wrap gap-3 items-center">
        <span className={"badge " + (issue ? "in_review" : "resolved")}>
          {issue ? "Search paused" : "Ready to search"}
        </span>
        <strong>
          {info.active} active · {info.chunks} indexed passages
        </strong>
      </div>
      <p className="muted">
        {issue ||
          [
            info.model,
            "Index " + info.index_id?.slice(0, 8),
            "Minimum similarity " + info.threshold,
          ].join(" · ")}
      </p>
    </div>
  );
}
function Editor({ row, close }: { row: Row | null; close: () => void }) {
  const [version, setVersion] = useState(row?.version || 1);
  const path = "/knowledge/" + row?.id;
  const doc = useResource<DocumentData>(path + "?version=" + version, !!row);
  const value = doc.data;
  const writable = !row || (row.active && row.version === version);
  const [problem, report] = useState("");
  const save = useMutation({
    mutationFn: ({ path, method, body }: Change) => api(path, method, body),
    onSuccess: async () => {
      await cache.invalidateQueries();
      toast.success("Library updated. Rebuild the index to enable search.");
      close();
    },
  });
  return (
    <Modal
      title={row ? "Policy details" : "New policy"}
      description="Use public policy text only. Each saved update creates a permanent version."
      close={() => {
        if (!save.isPending) close();
      }}
    >
      {row && (
        <label>
          Policy version
          <select
            value={version}
            onChange={(e) => {
              setVersion(Number(e.target.value));
              report("");
            }}
            disabled={save.isPending}
          >
            {Array.from({ length: row.version }, (_, i) => row.version - i).map(
              (v) => (
                <option value={v} key={v}>
                  Version {v}
                  {v === row.version ? " (latest)" : ""}
                </option>
              ),
            )}
          </select>
        </label>
      )}
      {row && doc.error ? (
        <Failure error={doc.error} retry={doc.refetch} />
      ) : row && !value ? (
        <Loading />
      ) : (
        <form
          key={version}
          className="stack mt-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!writable || save.isPending) return;
            const body = Object.fromEntries(new FormData(e.currentTarget));
            save.mutate(
              row
                ? { path, method: "PATCH", body: { ...body, version } }
                : { path: "/knowledge", method: "POST", body },
            );
          }}
        >
          <label>
            Policy title
            <input
              name="title"
              defaultValue={value?.title}
              maxLength={120}
              required
              readOnly={!writable}
            />
          </label>
          <label>
            Category
            <input
              name="category"
              defaultValue={value?.category}
              maxLength={60}
              required
              readOnly={!writable}
            />
          </label>
          {writable && (
            <label>
              Import plain text (optional)
              <input
                type="file"
                accept=".txt,text/plain"
                onChange={async (e) => {
                  const file = e.target.files?.[0],
                    form = e.target.form;
                  if (!file || !form) return;
                  try {
                    if (
                      !file.name.toLowerCase().endsWith(".txt") ||
                      file.size > 24000
                    )
                      throw new Error();
                    const content = new TextDecoder("utf-8", {
                      fatal: true,
                    }).decode(await file.arrayBuffer());
                    if (
                      content.length > 10000 ||
                      !content.trim() ||
                      content.includes("\0")
                    )
                      throw new Error();
                    const field = form.elements.namedItem(
                      "content",
                    ) as HTMLTextAreaElement;
                    field.value = content;
                    report("");
                  } catch {
                    report(
                      "Choose a UTF-8 .txt file up to 24 KB and 10,000 characters.",
                    );
                  }
                }}
              />
            </label>
          )}
          {problem && (
            <p role="alert" className="failure">
              {problem}
            </p>
          )}
          <label>
            Policy text
            <textarea
              name="content"
              required
              rows={6}
              defaultValue={value?.content}
              maxLength={10000}
              readOnly={!writable}
            />
          </label>
          {value && (
            <details>
              <summary>
                {value.chunks.length} saved passages · {date(value.created_at)}
              </summary>
              {value.chunks.map((c) => (
                <div key={c.source} className="policy-source">
                  <strong>{c.source}</strong>
                  <p>{c.text}</p>
                </div>
              ))}
            </details>
          )}
          {save.error && <Failure error={save.error} />}
          {writable && (
            <div className="actions">
              {row && (
                <Button
                  variant="warn"
                  type="button"
                  disabled={save.isPending}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Deactivate this policy? Its history will remain available.",
                      )
                    )
                      save.mutate({
                        method: "DELETE",
                        path: path + "?version=" + version,
                      });
                  }}
                >
                  Deactivate
                </Button>
              )}
              <Button disabled={save.isPending}>
                {row ? "Save new version" : "Create policy"}
              </Button>
            </div>
          )}
        </form>
      )}
    </Modal>
  );
}

export function Library() {
  const info = useResource<LibraryState>("/knowledge/status");
  const docs = useResource<Row[]>("/knowledge");
  const [editor, edit] = useState<Row | null>();
  const [filter, set] = useState("");
  const action = useMutation({
    mutationFn: (task: string) => api("/knowledge/" + task, "POST"),
    onSuccess: async (_, task) => {
      await cache.invalidateQueries();
      toast.success(
        task === "reindex" ? "Index rebuilt" : "Example policies added",
      );
    },
  });
  const rows = docs.data?.filter((d) =>
    (d.title + " " + d.category)
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  );
  return (
    <>
      <PageTitle
        title="Knowledge base"
        subtitle="Manage the policies staff can cite in a reply."
        action={
          <Button onClick={() => edit(null)}>
            <BookPlus />
            New policy
          </Button>
        }
      />
      <div className="stack">
        <section className="card panel stack">
          <div className="spread">
            {info.error ? (
              <Failure error={info.error} retry={info.refetch} />
            ) : info.data ? (
              <Status info={info.data} />
            ) : (
              <Loading />
            )}
            <Button
              variant="outline"
              disabled={
                action.isPending ||
                !info.data ||
                info.data.runtime !== "loaded" ||
                !info.data.revision
              }
              onClick={() => action.mutate("reindex")}
            >
              <RefreshCw />
              {action.isPending ? "Updating…" : "Rebuild index"}
            </Button>
          </div>
          {action.error && <Failure error={action.error} />}
        </section>
        <section className="card panel stack">
          <div className="spread">
            <h2>Policies</h2>
            <input
              type="search"
              aria-label="Search policies"
              placeholder="Filter by title or category"
              value={filter}
              onChange={(e) => set(e.target.value)}
              className="max-w-xs"
            />
          </div>
          {docs.error ? (
            <Failure error={docs.error} retry={docs.refetch} />
          ) : !rows ? (
            <Loading />
          ) : !rows.length ? (
            <Empty
              title={filter ? "No matching policies" : "Build your library"}
            >
              {filter ? (
                "Try another title or category."
              ) : (
                <div className="stack">
                  <p>
                    Create a policy or start with ten simulated store policies.
                  </p>
                  <Button
                    variant="outline"
                    disabled={action.isPending}
                    onClick={() => action.mutate("examples")}
                  >
                    <LibraryBig />
                    Add example policies
                  </Button>
                </div>
              )}
            </Empty>
          ) : (
            <div>
              {rows.map((row) => (
                <button
                  key={row.id}
                  className="policy-row"
                  onClick={() => edit(row)}
                >
                  <span>
                    <strong>{row.title}</strong>
                    <span className="muted meta block">
                      {row.category} · Version {row.version} ·{" "}
                      {date(row.updated_at)}
                    </span>
                  </span>
                  <span
                    className={
                      "badge " + (row.active ? "resolved" : "in_review")
                    }
                  >
                    {row.active ? "Active" : "Inactive"}
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>
      {editor !== undefined && (
        <Editor row={editor} close={() => edit(undefined)} />
      )}
    </>
  );
}

export function Playground() {
  const status = useResource<LibraryState>("/knowledge/status");
  const [question, set] = useState("");
  const run = useMutation({
    mutationFn: () => api<Answer>("/ai/playground", "POST", { question }),
  });
  const result = run.data;
  return (
    <>
      <PageTitle
        title="Playground"
        subtitle="Test a policy question without creating a ticket or sending a reply."
      />
      <div className="stack">
        <form
          className="card panel stack"
          onSubmit={(e) => {
            e.preventDefault();
            run.mutate();
          }}
        >
          {status.error ? (
            <Failure error={status.error} retry={status.refetch} />
          ) : status.data ? (
            <Status info={status.data} />
          ) : (
            <Loading />
          )}
          <label>
            Policy question
            <textarea
              value={question}
              placeholder="How do I track my order?"
              maxLength={600}
              required
              rows={3}
              onChange={(e) => {
                set(e.target.value);
                run.reset();
              }}
              disabled={run.isPending}
            />
          </label>
          <div className="spread">
            <p className="muted">
              Use test questions without personal details.
            </p>
            <Button
              disabled={
                run.isPending ||
                !question.trim() ||
                !status.data ||
                !!availability(status.data)
              }
            >
              <Search />
              {run.isPending ? "Searching…" : "Test question"}
            </Button>
          </div>
          {run.error && <Failure error={run.error} />}
        </form>
        {result && (
          <section className="card panel stack" aria-live="polite">
            <div className="spread">
              <h2>{result.draft ? "Suggested reply" : "No draft"}</h2>
              <span className="muted meta">
                {result.latency_ms.toFixed(1)} ms · {result.model} ·{" "}
                {result.index_id.slice(0, 8)}
              </span>
            </div>
            {result.index_id !== status.data?.index_id ||
            !status.data?.fresh ? (
              <p className="failure">
                The index changed. Test again after rebuilding.
              </p>
            ) : (
              <>
                <div className="callout">
                  {result.draft || abstention(result.reason || "")}
                </div>
                {result.hits.length > 0 && (
                  <>
                    <h3>Retrieved passages</h3>
                    <p className="muted">
                      Review the source before using it. Similarity measures how
                      closely the texts match.
                    </p>
                    {result.hits.map((h) => (
                      <Source
                        key={h.source}
                        hit={h}
                        selected={h.source === result.citation}
                      />
                    ))}
                  </>
                )}
              </>
            )}
          </section>
        )}
      </div>
    </>
  );
}

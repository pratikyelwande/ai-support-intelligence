import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  ArrowUpRight,
  CheckCheck,
  Clock3,
  Inbox,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  LineChart,
  Line,
  Legend,
  Tooltip,
} from "recharts";
import { human, percent, statuses, useResource, type Status } from "./api";
import { Button, Empty, Failure, Loading, PageTitle } from "./ui";

type Breakdown = { intent: string | null; priority: string; count: number };
export function aggregate(rows: Breakdown[]) {
  const counts = new Map<string, number>();
  for (const row of rows) {
    const label = row.intent ? human(row.intent) : "Unclassified";
    counts.set(label, (counts.get(label) ?? 0) + row.count);
  }
  return [...counts]
    .map(([label, count]) => ({ label, count }))
    .sort((a, b) => b.count - a.count);
}
export function Dashboard() {
  const overview = useResource<{
    total: number;
    by_status: Partial<Record<Status, number>>;
  }>("/analytics/overview");
  const breakdown = useResource<Breakdown[]>("/analytics/tickets");
  const total = overview.data?.total;
  const data = aggregate(breakdown.data ?? []).slice(0, 7);
  const icons = [Inbox, Clock3, ArrowUpRight, CheckCheck];
  return (
    <>
      <PageTitle
        title="Overview"
        subtitle="Live counts for the tickets you can access."
        action={
          <Button asChild>
            <Link to="/tickets">
              Open queue
              <ArrowRight />
            </Link>
          </Button>
        }
      />
      {overview.error ? (
        <Failure error={overview.error} retry={overview.refetch} />
      ) : !overview.data ? (
        <Loading />
      ) : (
        <div className="stats">
          {statuses.map((s, i) => {
            const Icon = icons[i],
              count = overview.data.by_status[s] ?? 0;
            return (
              <Link
                className="card panel metric"
                key={s}
                to={"/tickets?status=" + s}
              >
                <div className="flex items-center gap-2">
                  <span className={"badge " + s}>
                    <Icon size={18} />
                  </span>
                  {human(s)}
                </div>
                <strong>{count}</strong>
                <span className="meta muted">
                  {total
                    ? Math.round((count * 100) / total) +
                      "% of " +
                      total +
                      " tickets"
                    : "No tickets yet"}
                </span>
              </Link>
            );
          })}
        </div>
      )}
      <section className="card panel mt-6">
        <h2>Top ticket intents</h2>
        <p className="muted mt-1">
          Confirmed labels take precedence over model suggestions.
        </p>
        {breakdown.error ? (
          <Failure error={breakdown.error} retry={breakdown.refetch} />
        ) : !breakdown.data ? (
          <Loading />
        ) : !data.length ? (
          <Empty title="No ticket data yet">
            Intent counts will appear as requests come in.
          </Empty>
        ) : (
          <div className="chart mt-6">
            <ResponsiveContainer
              width="100%"
              height={Math.max(data.length * 52, 115)}
            >
              <BarChart
                layout="vertical"
                data={data}
                margin={{ right: 28, left: 4 }}
              >
                <CartesianGrid horizontal={false} stroke="var(--line)" />
                <XAxis
                  type="number"
                  allowDecimals={false}
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  type="category"
                  interval={0}
                  width={135}
                  dataKey="label"
                  tick={{ fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Bar
                  dataKey="count"
                  fill="var(--chart)"
                  barSize={18}
                  radius={[0, 5, 5, 0]}
                  label={{ position: "right", fill: "var(--ink)" }}
                />
              </BarChart>
            </ResponsiveContainer>
            <ul className="sr-only">
              {data.map((d) => (
                <li key={d.label}>
                  {d.label} {d.count}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </>
  );
}

type Scores = {
  precision: number;
  recall: number;
  "f1-score": number;
  support: number;
};
type Model = {
  labels: string[];
  report: { accuracy: number; "macro avg": Scores } & Record<string, Scores>;
  errors: number;
  calibrated: { ece: number; coverage: number; accepted_error: number | null };
  matrix: number[][];
};
type Selection = Model & {
  artifact: {
    bytes: number;
    history?: { epoch: number; train_loss: number; validation_loss: number }[];
  };
  latency_ms: number[];
  threshold: number;
};
type Report = {
  models: Record<string, Model>;
  count: number;
  selected: string;
};
const names: Record<string, string> = {
  lr: "Logistic regression",
  svm: "Linear SVM",
  lstm: "LSTM",
  distilbert: "DistilBERT",
};
export function Models() {
  const report = useResource<Report>("/evaluation/results");
  const [id, change] = useState("");
  const name = id || report.data?.selected || "";
  const detail = useResource<{ validation: Selection; dataset: string }>(
    "/models/" + name + "/metrics",
    !!name,
  );
  if (report.error)
    return <Failure error={report.error} retry={report.refetch} />;
  if (!report.data) return <Loading />;
  const { models, selected, count } = report.data;
  const current = models[name],
    val = detail.data?.validation;
  return (
    <>
      <PageTitle
        title="Model evaluation"
        subtitle={`Bitext v1 · ${count.toLocaleString()} held-out examples · Selected by validation macro F1`}
      />
      <section className="card panel stack">
        <h2>Holdout comparison</h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th>Accuracy</th>
                <th>Macro F1</th>
                <th>Errors</th>
                <th>Calibrated ECE</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(models).map(([k, m]) => (
                <tr key={k} className={k === name ? "chosen" : ""}>
                  <td>
                    <button className="text-link" onClick={() => change(k)}>
                      {names[k]}
                    </button>
                    {k === selected && (
                      <span className="badge resolved ml-2">Selected</span>
                    )}
                  </td>
                  <td>{percent(m.report.accuracy)}</td>
                  <td>{percent(m.report["macro avg"]["f1-score"])}</td>
                  <td>{m.errors}</td>
                  <td>{m.calibrated.ece.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">
          Synthetic examples can overstate real-world performance. ECE measures
          calibration error. Lower is better.
        </p>
      </section>
      <section className="card panel stack mt-6">
        <div className="spread">
          <h2>Model details</h2>
          <select
            aria-label="Inspect model"
            value={name}
            onChange={(e) => change(e.target.value)}
          >
            {Object.keys(models).map((k) => (
              <option value={k} key={k}>
                {names[k]}
              </option>
            ))}
          </select>
        </div>
        {detail.error ? (
          <Failure error={detail.error} retry={detail.refetch} />
        ) : !val ? (
          <Loading />
        ) : (
          <>
            <div className="stats">
              <div>
                CPU p50 / p95
                <strong>
                  {val.latency_ms.map((n) => n.toFixed(2)).join(" / ")} ms
                </strong>
              </div>
              <div>
                Artifact size
                <strong>{(val.artifact.bytes / 1048576).toFixed(1)} MiB</strong>
              </div>
              <div>
                Threshold<strong>{val.threshold}</strong>
              </div>
              <div>
                Coverage<strong>{percent(current.calibrated.coverage)}</strong>
              </div>
            </div>
            {val.artifact.history && (
              <>
                <h3>Loss by epoch</h3>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={230}>
                    <LineChart data={val.artifact.history}>
                      <CartesianGrid stroke="var(--line)" />
                      <XAxis dataKey="epoch" />
                      <YAxis width={42} />
                      <Legend />
                      <Tooltip
                        contentStyle={{
                          background: "var(--panel)",
                          borderColor: "var(--line)",
                        }}
                      />
                      <Line
                        name="Training"
                        dataKey="train_loss"
                        stroke="var(--chart)"
                        strokeWidth={2}
                      />
                      <Line
                        name="Validation"
                        dataKey="validation_loss"
                        stroke="var(--orange)"
                        strokeWidth={2}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}
          </>
        )}
        <details>
          <summary>Per-intent performance</summary>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Intent</th>
                  <th>Precision</th>
                  <th>Recall</th>
                  <th>F1</th>
                  <th>Support</th>
                </tr>
              </thead>
              <tbody>
                {current.labels.map((k) => (
                  <tr key={k}>
                    <td>{human(k)}</td>
                    <td>{percent(current.report[k].precision)}</td>
                    <td>{percent(current.report[k].recall)}</td>
                    <td>{percent(current.report[k]["f1-score"])}</td>
                    <td>{current.report[k].support}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
        <details>
          <summary>Confusion matrix</summary>
          <p className="muted my-3">
            Rows show actual intents. Column numbers correspond to the predicted
            row labels.
          </p>
          <div className="scroll">
            <table className="matrix">
              <thead>
                <tr>
                  <th>Actual / predicted</th>
                  {current.labels.map((l, i) => (
                    <th title={human(l)} key={l}>
                      {i + 1}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {current.matrix.map((row, i) => (
                  <tr key={i}>
                    <th>
                      {i + 1}. {human(current.labels[i])}
                    </th>
                    {row.map((n, j) => (
                      <td
                        className={i === j ? "chosen" : n ? "high" : "muted"}
                        key={j}
                      >
                        {n}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
    </>
  );
}

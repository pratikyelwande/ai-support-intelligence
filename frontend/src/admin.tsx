import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import { UserPlus } from "lucide-react";
import {
  api,
  cache,
  human,
  useResource,
  type Department,
  type Rule,
  type User,
} from "./api";
import { Button, Failure, Loading, Modal, PageTitle } from "./ui";

export function Admin() {
  const [offset, page] = useState(0);
  const users = useResource<User[]>("/admin/users?limit=21&offset=" + offset);
  const teams = useResource<Department[]>("/admin/departments");
  const rules = useResource<Rule[]>("/admin/routing");
  const [add, setAdd] = useState(false);
  const [intent, choose] = useState("");
  const rule = rules.data?.find((r) => r.intent === intent) ?? rules.data?.[0];
  const save = useMutation({
    mutationFn: ({
      path,
      body,
      method,
    }: {
      path: string;
      body: object;
      method: string;
    }) => api("/admin/" + path, method, body),
    onSuccess: () => {
      toast.success("Changes saved");
      setAdd(false);
      return cache.invalidateQueries();
    },
    onError: (e) => toast.error(e.message),
  });
  function submit(
    e: FormEvent<HTMLFormElement>,
    path: string,
    method = "POST",
  ) {
    e.preventDefault();
    const form = e.currentTarget;
    const body: Record<string, unknown> = Object.fromEntries(
      new FormData(form),
    );
    if (body.department_id) body.department_id = Number(body.department_id);
    if (method === "PUT") body.enabled = body.enabled === "on";
    save.mutate(
      { path, method, body },
      {
        onSuccess: () => {
          if (path === "departments") form.reset();
        },
      },
    );
  }
  const options = teams.data?.map((t) => (
    <option value={t.id} key={t.id}>
      {t.name}
    </option>
  ));
  return (
    <>
      <PageTitle
        title="Team & routing"
        subtitle="Manage access and route incoming tickets."
        action={
          <Button onClick={() => setAdd(true)}>
            <UserPlus />
            Add agent
          </Button>
        }
      />
      <fieldset disabled={save.isPending} className="stack min-w-0">
        <div className="grid gap-5 lg:grid-cols-2">
          <form
            className="card panel stack"
            onSubmit={(e) => submit(e, "departments")}
          >
            <h2>Departments</h2>
            {teams.error ? (
              <Failure error={teams.error} retry={teams.refetch} />
            ) : (
              <div className="flex gap-2 flex-wrap">
                {teams.data?.map((d) => (
                  <span key={d.id} className="badge resolved">
                    {d.name}
                  </span>
                ))}
              </div>
            )}
            <label>
              New department
              <input
                name="name"
                required
                maxLength={80}
                placeholder="Department name"
              />
            </label>
            <Button variant="outline">Add department</Button>
          </form>
          {rules.error ? (
            <Failure error={rules.error} retry={rules.refetch} />
          ) : rule ? (
            <form
              className="card panel stack"
              onSubmit={(e) => submit(e, "routing/" + rule.intent, "PUT")}
            >
              <h2>Routing rule</h2>
              <label>
                Intent
                <select
                  value={rule.intent}
                  onChange={(e) => choose(e.target.value)}
                >
                  {rules.data?.map((r) => (
                    <option key={r.intent} value={r.intent}>
                      {human(r.intent)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Send to
                <select
                  name="department_id"
                  required
                  key={
                    rule.intent + ":" + rule.department_id + ":" + !!teams.data
                  }
                  defaultValue={rule.department_id}
                >
                  {options}
                </select>
              </label>
              <label className="checkbox">
                <input
                  key={rule.intent + ":" + rule.enabled}
                  type="checkbox"
                  defaultChecked={rule.enabled}
                  name="enabled"
                />
                Enable routing
              </label>
              <Button>Save rule</Button>
            </form>
          ) : (
            <Loading />
          )}
        </div>
        <div className="card panel">
          <h2>Users</h2>
          {users.error ? (
            <Failure error={users.error} retry={users.refetch} />
          ) : users.data ? (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Role</th>
                    <th>Department</th>
                    <th>Access</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {users.data.slice(0, 20).map((u) => (
                    <tr key={u.id}>
                      <td>
                        {u.name}
                        <div className="muted meta">{u.email}</div>
                      </td>
                      <td>{human(u.role)}</td>
                      <td>
                        {teams.data?.find((d) => d.id === u.department_id)
                          ?.name || "—"}
                      </td>
                      <td>{u.is_active ? "Active" : "Disabled"}</td>
                      <td>
                        {u.role !== "admin" && (
                          <button
                            className="text-link"
                            onClick={() => {
                              if (
                                window.confirm(
                                  (u.is_active ? "Disable " : "Enable ") +
                                    u.name +
                                    "?",
                                )
                              )
                                save.mutate({
                                  path: "users/" + u.id,
                                  body: { is_active: !u.is_active },
                                  method: "PATCH",
                                });
                            }}
                          >
                            {u.is_active ? "Disable" : "Enable"}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Loading />
          )}
          {(offset > 0 || users.data?.length === 21) && (
            <div className="pagination">
              <Button
                variant="outline"
                disabled={!offset}
                onClick={() => page(offset - 20)}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                disabled={users.data?.length !== 21}
                onClick={() => page(offset + 20)}
              >
                Next
              </Button>
            </div>
          )}
        </div>
      </fieldset>
      {add && (
        <Modal
          title="Add agent"
          description="Grant an agent access to one department’s queue."
          close={() => {
            if (!save.isPending) setAdd(false);
          }}
        >
          <form className="stack" onSubmit={(e) => submit(e, "agents")}>
            <label>
              Full name
              <input required name="name" maxLength={100} />
            </label>
            <label>
              Email address
              <input required type="email" name="email" />
            </label>
            <label>
              Password
              <input
                required
                name="password"
                type="password"
                autoComplete="new-password"
                minLength={12}
                maxLength={128}
                placeholder="At least 12 characters"
              />
            </label>
            <label>
              Department
              <select name="department_id" required>
                {options}
              </select>
            </label>
            <Button disabled={save.isPending}>Create agent</Button>
          </form>
        </Modal>
      )}
    </>
  );
}

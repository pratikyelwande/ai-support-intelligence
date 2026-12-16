# Linux demo operations

Serve the compiled React app and `/api/v1/` on one HTTPS origin. Nginx forwards API requests to one Uvicorn process on `127.0.0.1:8000`. Only this process talks to PostgreSQL and loads optional local models. The [release rehearsal](RELEASE.md) used loopback, a temporary certificate and synthetic accounts. The following steps describe installation on a separate Linux host.

## Prepare an immutable release

Use a dedicated host with systemd, Nginx, PostgreSQL 16, uv, Python 3.12 and Node 24 with npm. The [test host](RELEASE.md#warm-response-times) had a two-CPU quota and 8 GiB memory. Size storage for two release directories, the database, build caches and recoverable backups. Keep the previous version until acceptance checks pass.

Use a regular deployment account with read access to the repository, write access to `/opt/support/releases` and a matching non-superuser PostgreSQL login. The examples assume local Unix socket peer authentication. Create a separate locked Linux service user and a matching unprivileged database role once on a fresh host. Substitute your own existing account names if needed.

```sh
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin support
sudo install -d -m 0755 /opt/support /var/www/support /var/www/support/releases
sudo install -d -o "$(id -un)" -m 0755 /opt/support/releases
sudo install -d -m 0700 /etc/support /etc/support/tls
sudo -u postgres createuser --no-superuser --no-createdb --no-createrole "$(id -un)"
sudo -u postgres createuser --no-superuser --no-createdb --no-createrole support
sudo -u postgres createdb --owner="$(id -un)" support
```

Using Bash from a clean, reviewed checkout, export the exact commit. Build the virtual environment in its final location. `ProtectHome=yes` makes interpreters under a personal home directory inaccessible to the service. Use a system-wide Python installation and adjust the interpreter path below. Keep all release files readable by `support` and writable only by the deployer. Build as the deployer with no secrets in the frontend environment.

```sh
set -euo pipefail
umask 022
version=$(git rev-parse HEAD)
release="/opt/support/releases/$version"
web="/var/www/support/releases/$version"
mkdir "$release"
git archive "$version" | tar -x -C "$release"
cd "$release"
uv sync --locked --no-dev --python /usr/bin/python3.12
(cd frontend && npm ci && npm run build)
sudo mkdir "$web"
sudo cp -R frontend/dist/. "$web/"
```

The base installation supports manual triage. For local policy search, run the following before locking down access. This extra also includes the classifier runtime. For intent prediction restore the [verified checkpoint and tokenizer](BACKEND.md#model-files-and-readiness) to the paths inside this release. The download tool creates private files. Grant the service group read access to the caches, and repeat the group and permission commands for `artifacts/neural` after restoring the classifier. Ensure the parent directories are traversable by `support`.

```sh
uv sync --locked --no-dev --extra rag --python /usr/bin/python3.12
.venv/bin/python -m rag.model_files
sudo chgrp -R support .cache
chmod -R g+rX,o-rwx .cache
sudo -u support .venv/bin/python -c 'from rag.model_files import verified; verified("minilm"); verified("smol")'
```

Keep the Git SHA, lockfiles, [dataset version](DATASET.md), [selection report](selection.v1.json), [policy model manifest](../rag/models.json), Alembic revision and backup identifier together in the release record. Store the approved artifacts privately by digest. A new checkpoint or embedding revision needs its own evaluation and version. Keep raw training data off the server.

## Configure credentials and migrate

Use `sudoedit /etc/support/api.env` with root ownership and mode 0600. Set `DATABASE_URL=postgresql+psycopg:///support` for peer authentication, `JWT_SECRET` to a stable secret generated once with `openssl rand -hex 48` and `RAG_PROVIDER=off` or `local`. Never copy this file into Git or the static site. Remote PostgreSQL requires a separate service login, percent-encoded credentials and verified TLS. Use the database owner's connection for maintenance only. PostgreSQL tools take a native database name or libpq connection string. SQLAlchemy takes the `postgresql+psycopg` URL.

For upgrades, pause writes, take a backup and stop the old service before migrations. As the database owner in the release directory, run the following for the dedicated `public` schema. Review [grants.sql](../deploy/grants.sql) after schema changes. The script revokes public schema creation and grants the service role access to the application tables.

```sh
export DATABASE_URL=postgresql+psycopg:///support
.venv/bin/alembic upgrade head
.venv/bin/alembic check
psql -X -d support -v app_role=support -f deploy/grants.sql
.venv/bin/python -m backend.create_admin
unset DATABASE_URL
```

Run the interactive administrator command only on initial setup. Keep the service role separate from the owner. The service requires no migration rights.

## Start the service and HTTPS proxy

Install [support.service](../deploy/support.service) and [support.conf](../deploy/support.conf). The latter belongs in the Nginx `http` context. Replace every occurrence of `support.example.org` with the intended DNS name. Provision a trusted certificate chain and protected private key at the configured paths and arrange renewal with an Nginx reload. Use an isolated demo network, restrict who can connect and keep ports 8000 and 5432 private. Only use the test certificate in the loopback rehearsal.

```sh
sudo ln -sfnT "$release" /opt/support/current
sudo ln -sfnT "$web" /var/www/support/current
sudo install -m 0644 deploy/support.service /etc/systemd/system/support.service
sudo install -m 0644 deploy/support.conf /etc/nginx/conf.d/support.conf
sudoedit /etc/nginx/conf.d/support.conf
sudo systemd-analyze verify /etc/systemd/system/support.service
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable support nginx
sudo systemctl restart support
sudo systemctl reload-or-restart nginx
```

## Check the running service

Probe from the host. Nginx hides these endpoints and interactive API docs from external clients. Use `curl -fsS http://127.0.0.1:8000/ready/core` for a manual installation.

| Probe | Success requires | Response to 503 |
| --- | --- | --- |
| `/health` | API process answers | Check `systemctl status support` and the journal if unreachable. |
| `/ready/core` | PostgreSQL, migration `0002` and all 27 routing labels | Check connectivity, privileges and migrations before admitting traffic. |
| `/ready` | Core and verified classifier loaded | Restore matching files and restart. Manual triage is still available with a healthy core. |
| `/ready/rag` | Core, loaded policy runtime and current nonempty index | Check the provider and files. Publish policies and rebuild the index. |

Expect 503 for disabled optional features. Readiness does not generate a reply or contact Ollama. As admin, follow the [policy walkthrough](RAG.md) and select **Rebuild index** after edits, deactivation, a model change or recovery. PostgreSQL stores the source versions and vectors. The first search reconstructs FAISS in memory. Check a citation in Playground, then [submit and approve a synthetic ticket](WEB.md#try-a-ticket) through the HTTPS site. Confirm the customer cannot read a pending draft.

## Monitor and recover

- Use `journalctl -u support` and correlate the response `X-Request-ID` with route, status and duration. Monitor readiness, 5xx, 429, latency and disk space. Restrict journal and proxy log access and retention. Avoid recording authorization headers, queries, prompts or bodies.
- The proxy enforces 32 KiB requests, 12 authentication requests per minute per IP with a burst of 12, and 30 API requests per second per IP with a burst of 60. Shared IPs share these limits. The API also bounds chunked input and uses two password slots, one classification slot and one policy worker per process. Timed-out work holds its slot until completion. Extra processes duplicate model memory.
- Cross-origin requests have no CORS grant. The browser stores bearer tokens in session storage. Review script injection risks, registration controls, sensitive data retention and abuse monitoring before considering public access. Use fictional data for demos.

Take a restricted backup before changes and on a schedule suited to acceptable data loss. Keep encrypted copies outside the host, test restores regularly and protect the separate secret and artifact stores. As the owner, set `BACKUP_DIR` to a private directory on protected storage. Use a **new empty database** for each drill. An administrator with database creation rights runs the `createdb` step.

```sh
umask 077
dump="${BACKUP_DIR:?set a backup directory}/support-$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump --format=custom --no-owner --no-acl --file="$dump" support
pg_restore --list "$dump" >/dev/null
sudo -u postgres createdb --owner="$(id -un)" support_recovery
pg_restore --exit-on-error --no-owner --no-acl --single-transaction --dbname=support_recovery "$dump"
psql -X -d support_recovery -v app_role=support -f deploy/grants.sql
DATABASE_URL=postgresql+psycopg:///support_recovery .venv/bin/alembic check
psql -X -d support_recovery -c 'SELECT version_num, (SELECT count(*) FROM routing_rules) AS routes FROM alembic_version'
```

Compare key record counts and exercise the service role on an isolated copy. For rollback, pause writes and preserve the failing database for reconciliation. If the old release supports the current schema, switch both `current` links back to the previous SHA. Otherwise restore the matching backup into a fresh database, apply the matching grants and point the service URL to the verified database. A restore can lose newer writes and revive old sessions. Reconcile changes, rotate the signing key and revoke restored sessions with `UPDATE refresh_sessions SET revoked_at = now() WHERE revoked_at IS NULL` before reopening access. Restore the previous proxy and unit configuration if changed. Repeat verification, reload systemd and Nginx, restart the API, rebuild the index and repeat the acceptance checks. Avoid downgrading through `0002` because that removes policy history.

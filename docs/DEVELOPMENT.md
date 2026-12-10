# Development and environment isolation

## Toolchain

Python 3.12; uv 0.13.4; Node 26; npm lockfile; Docker Engine/Compose on Linux or compatible macOS runtime. Prefer host-side development in the owner's local Mac checkout/worktree; agents do code edits and routine host checks there when available. Local Compose runs services and container-specific checks. Accelerated AI remains native on the Mac. `make check` does not require a model, NAS, cloud account or database.

```sh
cd backend
uv sync --locked --extra dev
uv run --locked ruff check .
uv run --locked pytest -m 'not integration' --allow-unix-socket
cd ../frontend
npm ci --ignore-scripts
npm test
npm run build
```

## Isolation

Use separate checkout/worktree, credentials, database, Compose project, port, mailbox/calendar test account and NAS share for each environment. The initial compose supports development/test only; API refuses staging and production. Never copy a production .env or data snapshot into development.

Development: `BUTLER_ENV=development`, `COMPOSE_PROJECT_NAME=local-assistant-core-dev`, HTTP port 8080 and HTTPS port 8443. Test: `BUTLER_ENV=test`, `COMPOSE_PROJECT_NAME=local-assistant-core-test`, HTTP port 18080, a separate HTTPS port and disposable synthetic DB. For each parallel batch worktree use a unique lowercase Compose project name `local-assistant-core-<batch>-<purpose>` and nonconflicting host ports. Future staging/prod use separately reviewed deployment manifests and secret provisioning after readiness gates pass.

The project name is the stable environment prefix. Keep the Compose service keys, volume keys (`postgres_data`, `caddy_data`, `caddy_config`) and network keys (`edge`, `app`, `data`, `ingress`) explicit in `infra/core/compose.yml`; Compose derives unique container, volume and network names from the project prefix and those keys. Do not assign a fixed `container_name` or a fixed global volume/network name, because that prevents isolated worktrees from coexisting. Current host bind mounts are limited to the read-only Caddy configuration and the optional read-only synthetic calendar fixture. The application source is built into images rather than mounted; rebuild after edits.

```sh
docker compose --env-file .env -p local-assistant-core-dev -f infra/core/compose.yml config --quiet
docker compose --env-file .env -p local-assistant-core-dev -f infra/core/compose.yml up -d --build
```

PostgreSQL remains internal. Only Caddy joins the non-internal ingress network needed for reliable host port publishing on Linux; API, migrations and web stay on internal networks. Never use `down -v` on a deployment containing valuable records. `.env` is not sourced as shell code. Treat `first-run.sh` as a developer helper, not CD.

## Dependency updates

Update manifests and regenerate uv.lock/package-lock.json in a focused PR. Run security audits and full checks; investigate advisories instead of suppressing them globally. Docker uses the committed lock. Base-image tags are versioned but still mutable: digest pinning and automated update review are release blockers documented in readiness.

Keep Spec Kit 1.2.3 setup separate from runtime dependencies. Its existing init script mutates scaffolding and installs extensions; review generated changes. Do not run setup as part of CI or application startup.

## Restricted role changes

The API must run as butler_runtime in development, with a generated runtime password distinct from the migration/admin secret. role_setup is privileged one-shot development provisioning, then exits; API contains only runtime DB credentials. Trusted administration uses migrate. Database fixtures use rollback/savepoints, not deletion of protected audit history. Tests that need concurrent commits use only the explicitly disposable PostgreSQL database and are reset through the destructive migration test. No owner guards are silently disabled for cleanup.

## Database-owner convention for fixtures

The default Compose migration owner is **`butler`**, not `postgres`; `migrate` and privileged `role_setup` use `BUTLER_POSTGRES_USER`. The API and DB-backed workers use **`butler_runtime`** with a distinct secret. The separate disposable PostgreSQL integration/restore harness explicitly uses **`postgres`**. Never infer authority from the engine/image name or copy a fixed-harness username assertion into a portable container fixture.

Before adding or changing a fixture, follow the [test-harness role matrix and ownership preflight](TESTING.md#database-users-container-tests-and-postgresql-tests-differ). Validate actual required ownership, retain synthetic target guards, prove runtime refusal before privileged seeding, and exercise CI's default owner rather than only a local override. Existing fixed-harness restore guards remain deliberate.

## MVP-01 owner rehearsal

For the named single-stack Mac rehearsal of the synthetic invoice journey (project `local-assistant-core-mvp01-owner`, ports 18081/18444) use `bash scripts/mvp01-owner.sh`; mounts, credentials, fixture and limits are in [MVP01_OWNER_REHEARSAL.md](MVP01_OWNER_REHEARSAL.md). It is not the CI harness and never replaces it.

## Node toolchain (Node 26)

The frontend, CI (`ci.yml`, `release-candidate.yml`), the `frontend/Dockerfile` image, `.nvmrc`, `frontend/package.json` `engines` and `scripts/readiness/versions.json` all name Node 26, and `@types/node` is kept on the same major as the runtime so TypeScript describes only APIs that exist where the code runs. Before this change CI tested on Node 22 while the image shipped a Node 26 build; they now match. A Node major upgrade is one change that moves all of those places together; Dependabot's minor and patch updates stay grouped and automatic, and its major `@types/node` pull request is the reminder for the next one. Node 22 is outside this contract: `engines` makes `npm ci` warn, and the readiness preflight reports a mismatch, until Node 26 is installed.

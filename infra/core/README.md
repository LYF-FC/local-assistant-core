# Butler development core

Services: PostgreSQL 17, one-shot Alembic migrations, FastAPI, built React/nginx and Caddy. Windmill/Home Assistant/AI workers are not deployed by this stack.

Caddy publishes 127.0.0.1:8080 by default. PostgreSQL has no host port. API, migrations and web use internal networks; only Caddy joins a non-internal ingress network for host port publishing. No production exposure, general egress gateway or remote-model capability is implemented.

One opt-in exception: `invoice-drafts.override.yml` with `--profile invoice-drafts` (spec 082) starts `invoice_model_relay` on its own non-internal network to reach the host model runtime. It publishes no port and forwards only the pinned local invoice model calls; the API gains only an internal network to it. See the [spec 082 contract](../../specs/082-mvp01-local-invoice-drafting/spec.md).

A second, separate opt-in exception: `answers-local.override.yml` with `--profile answers-local` (spec 116) starts `answer_model_relay` on its own internal network and its own host-facing network, for the pinned Qwen4 cited-answer model only. It shares no network, name, switch, pin, option or generation slot with the invoice relay, publishes no port and forwards only the manifest read and Butler's own answer request; the API gains only an internal network to it. See the [spec 116 contract](../../specs/116-local-qwen4-cited-answers-relay/spec.md). Owner approval of this topology is still pending.

[Spec 113](../../specs/113-bounded-qwen4-invoice-drafting/spec.md) adds three optional, invoice-only variables to that profile, passed to both the API and the relay: `BUTLER_INVOICE_DRAFT_THINK` (only `false`), `BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS` (0 to 1800) and `BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` (12 to 45). Unset keeps the spec 082 request and 12-second deadline; invalid values stop the API and the relay at start-up. Set them identically on both: the relay forwards only a request that matches its own values. Accepted forms are exact and identical for both: `think` is the lowercase word `false`; seconds are one to four ASCII digits (blank is unset; `0`, `no`, `off`, `False`, `1.0` or `1e1` are refused). The browser deadline for the opt-in local draft is a build argument, `VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS`: set it to the same value as the server deadline and the browser waits that long plus 8 seconds (20 seconds when blank or invalid, 53 at most); a value outside 12 to 45 is ignored.

From the root: `bash scripts/first-run.sh` creates a development .env with a generated DB password, then builds the shell. Alternatively use `docker compose --env-file .env -p butler-dev -f infra/core/compose.yml up -d --build`. Separate project names, credentials and ports are required for separate environments.

`bash scripts/healthcheck.sh` exits nonzero when core checks fail. /health is Caddy liveness; /api/v1/live is API liveness; /api/v1/health is DB-backed readiness. Inference is optional and does not gate deterministic health. Speech is deliberately unavailable until spec 001.

Stop with `docker compose --env-file .env -p butler-dev -f infra/core/compose.yml down`. Never add -v to a normal stop: it deletes persistent volumes. The CI smoke uses a dedicated disposable project and intentionally deletes only its synthetic volumes.

Active PostgreSQL remains on local storage; Synology is for original documents, archives and protected backups. No backup/production deployment schedule is configured. See ../../docs/BACKUP_RESTORE.md and ../../docs/V0_1_READINESS.md.

# Deployment — port 2026 only

## Target and preparation

- Server: `192.168.10.20`; requested site: `http://192.168.10.20:2026`.
- Compose project: `plane-test`.
- Existing configuration: `/home/plane/company-crm-test-20261208/compose.yml`.
- Release evidence/backups: `/home/plane/crm-performance-20261216`.
- GitHub branch: `main`. No container-registry push and no localhost application
  deployment are part of this release.

The API/web candidate images derive from the exact installed target images.
The API source overlay excludes credentials/environment files. The web overlay
contains the verified monorepo build and preserves old hashed assets for clients
already using the previous release. Caddy configuration is validated before use.

Before activation, save the target Compose file, installed image IDs, main-stack
image IDs/start timestamps, and a private custom-format dump of the **target test
database** on the server. Validate the dump's table of contents. Never copy
database/customer data or deployment secrets to GitHub.

## Activation

Update only the `api`, `worker`, `beat-worker` and `web` image references in the
target Compose document. Keep service environment, network, volume, port and
resource settings intact. Optionally enable low-rate sampled timings on the API
using `CRM_PERFORMANCE_SAMPLE_RATE`; leave public timing headers disabled.

Run the target Compose configuration validation, then recreate only those four
services with `--no-build --no-deps`. Do not recreate the proxy, databases,
Valkey, RabbitMQ, MinIO, main stack or unrelated applications. No new migration
is required by this release.

Require Django checks, public API/login/hashed assets, new source hashes and
service health to pass. Check that the main-stack image IDs and start timestamps
match the pre-release snapshot. Verify the new site on port 2026. Preserve the
backup and the previous images until acceptance.

Activation scripts include a failure trap restoring the exact saved target
Compose document and previous application images. Deployment status and final
commit identity are recorded after completion; preparation alone is not proof
that activation happened.

## Completed release

The initial application revision `d402f76628baa31490566dde43c17bf5d2fe5e19` was
published on port 2026. API/web health, Django checks, exact source/artifact hashes, public
login/CSRF/assets and read-only category/report/organization checks passed.
The main API/web image IDs and start timestamps are unchanged. Later commits
contain synchronization tooling, tests and evidence; they do not imply a main
application deployment.

The one-way merge is **manual only**, explicitly selected by the user. No systemd
timer or persistent sync service is installed. See `scripts/crm_sync/README.md`
for the manual commands, conflict policy and retained private target backup.
Existing test edits are preserved; the two environments are not identical mirrors.

## Active chart roster release

API revision `a617101a9c1e36510d728b1ad94bb4d41c6abc61` was activated on port 2026,
including the worker and beat-worker. Its 1068 API file hashes matched the local
archive. The web source did not change; the existing verified web image remains.
Only the three API services were recreated. Main API/web and target web/proxy
image IDs and start timestamps remained unchanged.

Private backup/evidence directory: `/home/plane/crm-org-roster-20261216`.
The saved Compose document and target database dump were validated before
activation. Django checks and the exact-roster read-only verification passed:
25 active company accounts, 24 people recorded in the active chart, eight units,
12 eligible idle cards, zero outside-chart cards, and unchanged workload totals
for each displayed person. An ordinary unprivileged user still receives 403.
This publication does not activate or run automatic data synchronization.

## Administrative project label follow-up

The current API/web revision is `3220d56cfd56d51387ada92b90676d56787fae09` on
port 2026. It displays the selected project for legacy administrative tickets
without changing native scope or access. Candidate file/index hashes, Django
checks and read-only verification of the three affected existing records passed.
Backup/evidence: `/home/plane/crm-admin-project-20261216`. Main and the target proxy
remain unchanged. Details: `docs/architecture/administrative-project-display.md`.

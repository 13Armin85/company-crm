# Deployment — production and test

## Latest authorized scope

The user explicitly requested full publication to **both** existing environments:
`http://192.168.10.20` and `http://192.168.10.20:2026`. Earlier port-2026-only
sections below describe preceding releases, not a restriction on this request.

Release directory: `/home/plane/crm-both-release-20261216` (private). Both database
dumps were validated before activation. Exact preceding production override and
test Compose configurations are saved as `production.before.yml` and
`test.before.json`. Candidate API/web images derive from each environment's own
installed images, retain its environment/settings, and carry the same main code.
All 1069 API source hashes and both served web artifacts are checked. Candidate
read-only migration/feature checks passed for both databases with no pending
migrations. No destructive migration, registry push or local deployment occurs.

Activation is sequential: test first, then production. Only `api`, `worker`,
`beat-worker` and `web` are recreated in each stack. Existing proxy/ports,
databases, message brokers, object stores and other applications remain running.
API monitoring uses a 5% numeric timing sample with public timing headers off.
The failure handler restores the exact prior configurations and images for
environments already changed. No database is restored as part of normal rollback.
Manual-only data synchronization remains unchanged.

### Completed dual publication

Runtime revision `b628f4777e7e5a9f6f4ed5851ae044bb0f0624d9` is published on both
origins. Production uses `company-crm-api:both-20261216-production` and
`company-crm-web:both-20261216-production`; test uses the corresponding `-test`
tags. API, worker, beat-worker and web carry that same source revision in each
environment. Later documentation commits do not change application code.

Both API/web pairs are healthy, both Celery workers answered control pings, and
all 1069 API source hashes, entrypoint modes/syntax, migration checks and served
web index hashes passed. Live feature verification passed in both environments:
chart-only cards, both category columns, legacy administrative project labels and
no internal-decision report suggestions. The snapshot had 15 eligible production
cards and 12 test cards; data is intentionally independent, so those counts need
not be equal. Each had eight active units and three legacy project labels.

Independent headless Edge checks passed on both origins at 1280/390/320 px:
CSRF/login ready, API/auth stays on its own origin, hashed scripts are immutable,
missing assets return 404, and there are no page errors or document overflow.
Environment-specific database/broker/object-storage settings, secret keys,
public URLs and worker counts were compared to their pre-release values without
printing credentials. Unrelated container IDs/start times and proxy port bindings
are unchanged. Both pre-release database backups remain private on the server.

### Cross-platform archive correction

The first production activation exposed a packaging error: Windows filesystem
permissions replaced executable entrypoint modes with `0666`. Automatic rollback
restored the exact prior images/configuration in both environments, and both
API/web pairs were confirmed healthy. No database restore was performed.

The corrected archive derives file modes from `git ls-files --stage`: `100755`
becomes `0755`, ordinary tracked files become `0644`. It retains the original LF
bytes. Preflight now checks every `/code/bin/*.sh` for executable mode, LF line
endings and `bash -n` syntax in addition to source hashes and feature contracts.
Both corrected environment candidates passed these checks before the retry.

## Earlier port-2026 target and preparation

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

## Earlier test-only activation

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

API/web revision `3220d56cfd56d51387ada92b90676d56787fae09` was published on
port 2026. It displays the selected project for legacy administrative tickets
without changing native scope or access. Candidate file/index hashes, Django
checks and read-only verification of the three affected existing records passed.
Backup/evidence: `/home/plane/crm-admin-project-20261216`. Main and the target proxy
remain unchanged. Details: `docs/architecture/administrative-project-display.md`.

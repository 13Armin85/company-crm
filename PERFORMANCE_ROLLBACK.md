# Rollback — application images only

## Latest production and test publication

Private release directory: `/home/plane/crm-both-release-20261216`.

1. Restore `production.before.yml` to
   `/home/plane/company-crm-releases/release-20261130/release-20261130.override.yml`.
   Validate using the existing `compose-20261130.sh` wrapper, then run its
   `up -d --no-build --no-deps --wait api worker beat-worker web` command.
2. Restore `test.before.json` to `/home/plane/company-crm-test-20261208/compose.yml`.
   Validate and run `docker compose -p plane-test -f compose.yml up -d --no-build
--no-deps --wait api worker beat-worker web` from that directory.
3. Check both public origins, application health and login. Compare all unrelated
   container IDs/start times/port bindings with `stable.before.json`.

Retain previous image tags and validated `production.before.dump` /
`test.before.dump`. Do not restore those dumps over subsequent user work during
an ordinary code rollback. Keep the proxies, volumes and infrastructure running.

## Earlier API roster follow-up

Restore `/home/plane/crm-org-roster-20261216/compose.before.yml` to the target
`/home/plane/company-crm-test-20261208/compose.yml`, validate it, and recreate only
`api worker beat-worker` with `--no-build --no-deps`. This restores the preceding
verified API image. Keep the existing web/proxy and all data volumes. The private
target dump for this release is `database.before.dump` in that release directory;
normal application rollback does not restore it over later saved work.

## Earlier full application release

This release adds no schema migration or destructive data change. Normal rollback
restores application images/configuration; it does not restore an old database
over work saved since deployment.

1. Use the saved target file
   `/home/plane/crm-performance-20261216/compose.before.yml` to restore
   `/home/plane/company-crm-test-20261208/compose.yml`.
2. From the target directory run:

   ```sh
   docker compose -p plane-test -f compose.yml config --quiet
   docker compose -p plane-test -f compose.yml up -d --no-build --no-deps api worker beat-worker web
   ```

3. Check `http://192.168.10.20:2026`, the public API, application health and login.
   Compare the restored image IDs to `test-before.txt` in the release directory.
4. Confirm main-stack image IDs/start times still match `production-before.txt`.
5. Keep the failed candidate, logs and source manifests for investigation.

Do not delete volumes, prune images/volumes, reset user preferences, flush Valkey,
change production port mappings or run `docker compose down -v`. Database restore
is a separate incident recovery action requiring an explicit data-loss review;
it is not part of this application rollback.

One-way synchronization is manual only. Stop invoking its runner to stop data
propagation. Application-image rollback does not undo successful data merges.
The private pre-merge target dump is retained separately under
`/home/plane/crm-one-way-sync-20261216/test-before-first-merge.dump`; do not restore
it over later test work without reviewing the records that would be replaced.

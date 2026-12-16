# Rollback — application images only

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

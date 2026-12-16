# One-way CRM synchronization

The selected deployment mode is **manual only**, confirmed by the user. No timer
or persistent synchronization service is installed. Updates on main will not
appear in test until this manual operation is invoked again.

`sync.py` reads a repeatable, read-only snapshot of the main database and merges
it into the independent test database. It never writes to the main database or
uploads to its object store. The runner joins both existing private networks;
application containers keep their original network/database settings.

The first run inserts missing source records and preserves differing test rows.
Later runs compare the preceding source snapshot with current source and test
values. Independent changes, including separate keys inside dynamic JSON fields,
are merged. Simultaneous edits of the same value keep the test value and produce
a private conflict report. Test-only records and test deletions are preserved.
Source soft deletions propagate through their ordinary fields. Physical deletions
are counted for review instead of cascading through independent test data.
Sessions, authentication tokens, migration history, scheduler state and generated
daily-report reminder receipts are excluded.

Native sidecars and configuration identities are matched using their declared
unique keys. Integer IDs of bridge rows are scoped to their tables. Different
workflow graphs remain distinct immutable snapshots: imported runs refer to the
source graph, while the independent test version stays active. One existing
test-only numbering conflict was resolved with the explicitly authorized `TEST-`
prefix; shared native ticket identifiers remain unchanged.

Object storage is copied in the same direction. Missing objects are copied;
changed source objects replace test objects only when the test object still
matches the preceding source version. Test-only objects and deletions remain.
Database and object-store transactions are separate; an interrupted file copy
retries on the next run. Do not treat the two environments as equal replicas.

Configuration, credentials, source baselines and conflict reports belong only in
the private server state directory. Nothing in that directory belongs in Git.
Source/destination database schema or uniqueness conflicts stop and roll back
the database merge. The next run retries; no partial database merge is committed.
An optimistic row comparison aborts when a test record changes during the merge.
Use the last successful report and systemd status to detect failures.

Run the merge unit tests with:

```sh
python -m unittest discover -s scripts/crm_sync -p test_merge.py
```

Run all unit tests with `-p 'test_*.py'`. `integration_postgres.py` requires
`CRM_SYNC_TEST_DSN` pointing to a disposable PostgreSQL instance and permission to
create/drop two uniquely named temporary databases. It exercises recursive JSON
merging, duplicate numeric bridge IDs, uniqueness rollback, independent deletion,
native identity matching and test-only renumbering.

The installed server runner is invoked manually through SSH:

```sh
sudo bash /home/plane/crm-performance-20261216/prepare-sync.sh
sudo bash /home/plane/crm-performance-20261216/run-sync.sh
```

The first command refreshes private endpoint addresses from the existing stacks;
the second runs the merge once. Its configuration and last successful report are
under `/home/plane/crm-one-way-sync-20261216` (private). The pre-merge target dump
is retained there as `test-before-first-merge.dump`. The `source_deletions` count
means prior snapshot keys now absent, including keys remapped to existing logical
identities; those rows are retained, never physically removed by the merger.

To stop propagation, do not invoke the runner. Main needs no restart or deployment.

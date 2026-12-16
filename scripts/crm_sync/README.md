# One-way CRM synchronization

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

To stop propagation, stop and disable the dedicated systemd timer. Leave the main
stack running. No application deployment or restart on main is required.

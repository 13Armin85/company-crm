"""Poll a read-only source snapshot; merge into an independent test database.

Credentials and merge baselines stay in a private server directory. Never run
this against an unverified destination. No production connection accepts writes.
"""

import hashlib
import json
import os
import sqlite3
import time
import tempfile
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb as Json

from merge import merge_row

# Runtime/session/scheduler state belongs to each environment independently.
EXCLUDED = {
    "django_migrations",
    "django_session",
    "sessions",
    "api_tokens",
    "social_auth",
    "user_tokens",
    "oauth_access_tokens",
    "oauth_refresh_tokens",
}
EXCLUDED_PREFIXES = ("django_celery_", "token_blacklist_", "silk_")


def tables(connection):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
        )
        names = {row[0] for row in cursor}
        result = {}
        for name in sorted(names):
            if name in EXCLUDED or name.startswith(EXCLUDED_PREFIXES):
                continue
            cursor.execute(
                """SELECT a.attname FROM pg_index i JOIN pg_attribute a
                ON a.attrelid=i.indrelid AND a.attnum=ANY(i.indkey)
                WHERE i.indrelid=%s::regclass AND i.indisprimary ORDER BY a.attnum""",
                ("public." + name,),
            )
            keys = [row[0] for row in cursor]
            if len(keys) != 1:
                raise RuntimeError("Unsupported primary key: " + name)
            result[name] = keys[0]
        return result


def rows(connection, table, key):
    with connection.cursor() as cursor:
        query = sql.SQL("SELECT {}::text,to_jsonb(t) FROM public.{} t").format(
            sql.Identifier(key), sql.Identifier(table)
        )
        if table == "crm_entity_events":
            query += sql.SQL(" WHERE event_type <> 'daily_report.reminder_sent'")
        cursor.execute(query)
        return dict(cursor.fetchall())


def main():
    config = json.loads(Path(os.environ["CRM_SYNC_CONFIG"]).read_text())
    if config["source"] == config["target"]:
        raise RuntimeError("Source and target must differ")
    state = sqlite3.connect(config["state"])
    state.execute(
        "CREATE TABLE IF NOT EXISTS baseline (table_name TEXT, row_key TEXT, data TEXT, PRIMARY KEY(table_name,row_key))"
    )
    started = time.monotonic()
    report = dict(inserted=0, updated=0, conflicts=0, source_deletions=0, tables=0)
    conflicts = []
    with (
        psycopg.connect(
            config["source"],
            options="-c default_transaction_read_only=on -c statement_timeout=60000",
            application_name="crm_one_way_source_readonly",
        ) as source,
        psycopg.connect(
            config["target"], application_name="crm_one_way_test_destination"
        ) as target,
    ):
        source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with target.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(20261216,2026)")
            if not cursor.fetchone()[0]:
                raise RuntimeError("Another synchronization is running")
            cursor.execute("SET LOCAL lock_timeout='3s'")
            cursor.execute("SET LOCAL statement_timeout='60s'")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
        source_tables, target_tables = tables(source), tables(target)
        if source_tables != target_tables:
            raise RuntimeError(
                "Source/target schema table mismatch; no merge performed"
            )
        snapshots = {}
        for table, key in source_tables.items():
            current, destination = rows(source, table, key), rows(target, table, key)
            previous = {
                row_key: json.loads(data)
                for row_key, data in state.execute(
                    "SELECT row_key,data FROM baseline WHERE table_name=?", (table,)
                )
            }
            snapshots[table] = current
            report["tables"] += 1
            for row_key, record in current.items():
                existing = destination.get(row_key)
                # Local deletion is an independent test change; do not resurrect it.
                if existing is None and row_key in previous:
                    if record != previous[row_key]:
                        report["conflicts"] += 1
                    continue
                merged, fields = merge_row(previous.get(row_key), record, existing)
                if fields:
                    report["conflicts"] += len(fields)
                    conflicts.append(
                        {
                            "table": table,
                            "key_hash": hashlib.sha256(row_key.encode()).hexdigest(),
                            "fields": fields,
                        }
                    )
                if merged == existing:
                    continue
                with target.cursor() as cursor:
                    cursor.execute(
                        sql.SQL(
                            "SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass AND attnum>0 AND NOT attisdropped AND attgenerated='' ORDER BY attnum"
                        ),
                        ("public." + table,),
                    )
                    columns = [row[0] for row in cursor]
                    if set(columns) != set(record):
                        raise RuntimeError("Column mismatch: " + table)
                    identifiers = sql.SQL(",").join(map(sql.Identifier, columns))
                    if existing is None:
                        cursor.execute(
                            sql.SQL(
                                "INSERT INTO public.{} ({}) SELECT {} FROM jsonb_populate_record(NULL::public.{},%s::jsonb)"
                            ).format(
                                sql.Identifier(table),
                                identifiers,
                                identifiers,
                                sql.Identifier(table),
                            ),
                            (Json(merged),),
                        )
                        report["inserted"] += 1
                    else:
                        changed = [
                            name
                            for name in columns
                            if name != key and existing.get(name) != merged.get(name)
                        ]
                        assignments = sql.SQL(",").join(
                            sql.SQL("{}=s.{}").format(
                                sql.Identifier(name), sql.Identifier(name)
                            )
                            for name in changed
                        )
                        # Optimistic row comparison prevents overwriting concurrent test edits.
                        cursor.execute(
                            sql.SQL(
                                "UPDATE public.{} t SET {} FROM jsonb_populate_record(NULL::public.{},%s::jsonb) s WHERE t.{}=s.{} AND to_jsonb(t)=%s::jsonb"
                            ).format(
                                sql.Identifier(table),
                                assignments,
                                sql.Identifier(table),
                                sql.Identifier(key),
                                sql.Identifier(key),
                            ),
                            (Json(merged), Json(existing)),
                        )
                        if cursor.rowcount != 1:
                            raise RuntimeError(
                                "Concurrent destination edit; retry next run"
                            )
                        report["updated"] += 1
            with target.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_get_serial_sequence(%s,%s)", ("public." + table, key)
                )
                sequence = cursor.fetchone()[0]
                if sequence:
                    cursor.execute(
                        sql.SQL("SELECT max({}) FROM public.{}").format(
                            sql.Identifier(key), sql.Identifier(table)
                        )
                    )
                    maximum = cursor.fetchone()[0]
                    if maximum is not None:
                        cursor.execute(
                            "SELECT setval(%s,GREATEST(%s,nextval(%s)),true)",
                            (sequence, maximum, sequence),
                        )
            # Hard deletion may cascade through independent test rows. Keep and report.
            report["source_deletions"] += len(previous.keys() - current.keys())
        target.commit()  # Deferred foreign keys/uniqueness must pass before baseline moves.
        with state:
            for table, snapshot in snapshots.items():
                state.executemany(
                    "INSERT OR REPLACE INTO baseline VALUES (?,?,?)",
                    (
                        (table, key, json.dumps(value, sort_keys=True))
                        for key, value in snapshot.items()
                    ),
                )
    report.update(sync_objects(config, state))
    report["seconds"] = round(time.monotonic() - started, 2)
    Path(config["report"]).write_text(
        json.dumps({"summary": report, "conflicts": conflicts}, indent=2)
    )
    os.chmod(config["report"], 0o600)
    print("CRM_ONE_WAY_SYNC=" + json.dumps(report))


def sync_objects(config, state):
    if "objects" not in config:
        return {}
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    objects = config["objects"]

    def client(side):
        return boto3.client(
            "s3",
            endpoint_url=side["endpoint"],
            aws_access_key_id=side["key"],
            aws_secret_access_key=side["secret"],
            region_name="us-east-1",
            config=Config(
                signature_version="s3v4",
                connect_timeout=10,
                read_timeout=60,
                s3={"addressing_style": "path"},
            ),
        )

    source, target = client(objects["source"]), client(objects["target"])
    state.execute(
        "CREATE TABLE IF NOT EXISTS objects (object_key TEXT PRIMARY KEY, etag TEXT)"
    )
    copied, conflicts = 0, 0
    for page in source.get_paginator("list_objects_v2").paginate(
        Bucket=objects["source"]["bucket"]
    ):
        for item in page.get("Contents", []):
            key, etag = item["Key"], item["ETag"]
            old = state.execute(
                "SELECT etag FROM objects WHERE object_key=?", (key,)
            ).fetchone()
            if old and old[0] == etag:
                continue
            try:
                destination = target.head_object(
                    Bucket=objects["target"]["bucket"], Key=key
                )["ETag"]
            except ClientError as error:
                if error.response["Error"]["Code"] not in (
                    "404",
                    "NoSuchKey",
                    "NotFound",
                ):
                    raise
                destination = None
            if destination == etag:
                pass
            elif destination is not None and (not old or destination != old[0]):
                conflicts += 1
                continue
            elif destination is None and old:
                conflicts += 1  # Preserve an independent deletion in test.
                continue
            else:
                body = source.get_object(Bucket=objects["source"]["bucket"], Key=key)
                try:
                    with tempfile.SpooledTemporaryFile(
                        max_size=16 * 1024 * 1024
                    ) as content:
                        for chunk in body["Body"].iter_chunks(chunk_size=1024 * 1024):
                            content.write(chunk)
                        content.seek(0)
                        extra = {
                            name: body[name]
                            for name in (
                                "ContentType",
                                "ContentDisposition",
                                "CacheControl",
                                "Metadata",
                            )
                            if name in body
                        }
                        target.put_object(
                            Bucket=objects["target"]["bucket"],
                            Key=key,
                            Body=content,
                            **extra,
                        )
                    copied += 1
                finally:
                    body["Body"].close()
            with state:
                state.execute(
                    "INSERT OR REPLACE INTO objects VALUES (?,?)", (key, etag)
                )
    return {"objects_copied": copied, "object_conflicts": conflicts}


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Database exception messages can contain complete customer rows.
        print("CRM_ONE_WAY_SYNC_FAILED=" + type(error).__name__, file=sys.stderr)
        if isinstance(error, psycopg.Error):
            print(
                "SCHEMA_DIAGNOSTIC="
                + json.dumps(
                    {
                        "table": error.diag.table_name,
                        "constraint": error.diag.constraint_name,
                    }
                ),
                file=sys.stderr,
            )
        elif isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        raise SystemExit(1)

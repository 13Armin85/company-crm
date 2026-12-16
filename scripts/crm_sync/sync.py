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
import uuid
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


SOURCE_IDENTITIES = {}
SOURCE_CONNECTION = None
SOURCE_OVERRIDES = {}
TABLE_IDENTITIES = {}


def translate(value):
    if isinstance(value, str):
        return SOURCE_IDENTITIES.get(value, value)
    if isinstance(value, dict):
        return {
            SOURCE_IDENTITIES.get(key, key): translate(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [translate(item) for item in value]
    return value


def rows(connection, table, key):
    with connection.cursor() as cursor:
        query = sql.SQL("SELECT {}::text,to_jsonb(t) FROM public.{} t").format(
            sql.Identifier(key), sql.Identifier(table)
        )
        if table == "crm_entity_events":
            query += sql.SQL(" WHERE event_type <> 'daily_report.reminder_sent'")
        cursor.execute(query)
        data = dict(cursor.fetchall())
        if connection is SOURCE_CONNECTION:
            mapped = {}
            for identity, value in data.items():
                value = {**value, **SOURCE_OVERRIDES.get((table, identity), {})}
                scoped = TABLE_IDENTITIES.get((table, identity))
                if scoped:
                    value[key] = scoped[1]
                    identity = scoped[0]
                mapped[SOURCE_IDENTITIES.get(identity, identity)] = translate(value)
            return mapped
        return data


def prepare_native_identities(source, target, table_names):
    global SOURCE_CONNECTION
    SOURCE_IDENTITIES.clear()
    SOURCE_OVERRIDES.clear()
    TABLE_IDENTITIES.clear()
    SOURCE_CONNECTION = None
    # These are declared natural identities, never human record numbers.
    identities = [
        ("organization_permissions", ("workspace_id", "code")),
        ("organization_roles", ("workspace_id", "name")),
        ("organization_role_permissions", ("role_id", "permission_id")),
        ("user_organization_roles", ("workspace_id", "user_id", "role_id")),
        ("crm_entity_types", ("workspace_id", "code")),
        ("crm_lookup_categories", ("workspace_id", "code")),
        ("crm_lookup_values", ("category_id", "code")),
        ("crm_field_definitions", ("workspace_id", "code")),
        ("crm_form_layouts", ("entity_id",)),
        ("crm_form_versions", ("layout_id", "number")),
        ("crm_surface_configurations", ("workspace_id", "code")),
        ("crm_surface_values", ("workspace_id", "code", "object_id")),
        ("crm_entity_numbering_rules", ("field_id",)),
        ("issue_assignees", ("issue_id", "assignee_id")),
        ("project_members", ("project_id", "member_id")),
        ("workspace_members", ("workspace_id", "member_id")),
        ("organization_unit_members", ("unit_id", "user_id")),
        ("crm_workflow_definitions", ("entity_id", "subtype_id", "project_id", "kind")),
        ("crm_workflow_versions", ("definition_id", "number")),
    ]
    for table, columns in identities:
        if table not in table_names:
            continue
        destination_rows = rows(target, table, "id")
        destination = {
            tuple(row[name] for name in columns): key
            for key, row in destination_rows.items()
            if row.get("deleted_at") is None
        }
        for key, raw in rows(source, table, "id").items():
            row = translate(raw)
            existing = (
                destination.get(tuple(row[name] for name in columns))
                if row.get("deleted_at") is None
                else None
            )
            if (
                table == "crm_form_versions"
                and existing
                and row["schema"] != destination_rows[existing]["schema"]
            ):
                digest = hashlib.sha256(
                    json.dumps(row["schema"], sort_keys=True).encode()
                ).hexdigest()
                clone = str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL, "crm-source-form:" + key + ":" + digest
                    )
                )
                SOURCE_IDENTITIES[key] = clone
                SOURCE_OVERRIDES[(table, key)] = {
                    "number": 1500000000
                    + int(hashlib.sha256(clone.encode()).hexdigest()[:7], 16)
                }
                continue
            if table == "crm_workflow_versions":
                different = existing and any(
                    row[name] != destination_rows[existing][name]
                    for name in ("graph", "settings_snapshot")
                )
                active_test = any(
                    item["definition_id"] == row["definition_id"]
                    and item["status"] in ("published", "draft")
                    and item["id"] != key
                    for item in destination_rows.values()
                )
                if different or (
                    not existing
                    and active_test
                    and row["status"] in ("published", "draft")
                ):
                    # Preserve both immutable graphs. Imported instances point to
                    # the source graph; independent test defaults stay active.
                    digest = hashlib.sha256(
                        json.dumps(
                            [row["graph"], row["settings_snapshot"]], sort_keys=True
                        ).encode()
                    ).hexdigest()
                    clone = str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            "crm-source-workflow:" + key + ":" + digest,
                        )
                    )
                    number = 1500000000 + int(
                        hashlib.sha256(clone.encode()).hexdigest()[:7], 16
                    )
                    SOURCE_IDENTITIES[key] = clone
                    SOURCE_OVERRIDES[(table, key)] = {
                        "number": number,
                        "status": "retired",
                    }
                    continue
            if existing and existing != key:
                SOURCE_IDENTITIES[key] = existing
    if "crm_entity_records" in table_names:
        source_rows = {
            key: translate(row)
            for key, row in rows(source, "crm_entity_records", "id").items()
        }
        destination = {
            (row["entity_id"], row["source_id"]): key
            for key, row in rows(target, "crm_entity_records", "id").items()
            if row["source_id"]
        }
        for key, row in source_rows.items():
            existing = (
                destination.get((row["entity_id"], row["source_id"]))
                if row["source_id"]
                else None
            )
            if existing and existing != key:
                SOURCE_IDENTITIES[key] = existing
    SOURCE_CONNECTION = source
    # Bridge rows may have separate UUIDs despite the same declared unique
    # relation. Match only constraints made exclusively of foreign-key columns.
    # Human names, numbers, email addresses and record content are never guessed.
    with source.cursor() as cursor:
        cursor.execute("""SELECT t.relname, array_agg(a.attname ORDER BY k.ord)
            FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid
            JOIN pg_namespace n ON n.oid=t.relnamespace
            CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(num,ord)
            JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.num
            WHERE n.nspname='public' AND i.indisunique AND NOT i.indisprimary
              AND i.indexprs IS NULL
            GROUP BY t.relname,i.indexrelid
            HAVING bool_and(a.attnum IN (SELECT unnest(f.conkey) FROM pg_constraint f WHERE f.conrelid=t.oid AND f.contype='f'))""")
        bridges = [
            (table, columns)
            for table, columns in cursor
            if table in table_names
            and table not in {"crm_entity_records", "crm_workflow_versions"}
        ]
    for _ in range(3):
        for table, columns in bridges:
            key = table_names[table]
            target_rows = rows(target, table, key)
            destination = {
                tuple(row[name] for name in columns): identity
                for identity, row in target_rows.items()
                if row.get("deleted_at") is None
                and all(row[name] is not None for name in columns)
            }
            for identity, row in rows(source, table, key).items():
                original = row[key]
                existing = (
                    destination.get(tuple(row[name] for name in columns))
                    if row.get("deleted_at") is None
                    else None
                )
                if (
                    existing
                    and existing != identity
                    and original not in SOURCE_IDENTITIES
                ):
                    if isinstance(original, int):
                        TABLE_IDENTITIES[(table, identity)] = (
                            existing,
                            target_rows[existing][key],
                        )
                    else:
                        SOURCE_IDENTITIES[original] = existing
    return len(SOURCE_IDENTITIES)


def renumber_test_conflicts(source, target, table_names):
    required = {"crm_entity_records", "crm_entity_number_values", "issues"}
    if not required.issubset(table_names):
        return 0
    original = rows(source, "crm_entity_records", "id")
    originals = {(row["entity_id"], row["number"]) for row in original.values()}
    source_issues = rows(source, "issues", "id")
    test_records = rows(target, "crm_entity_records", "id")
    reservations = rows(source, "crm_entity_number_values", "id")
    test_reservations = rows(target, "crm_entity_number_values", "id")
    reserved = {
        (row["rule_id"], row["value"]): row["record_id"]
        for row in reservations.values()
    }
    conflicts = {
        key
        for key, row in test_records.items()
        if key not in original and (row["entity_id"], row["number"]) in originals
    }
    conflicts |= {
        row["record_id"]
        for row in test_reservations.values()
        if (row["rule_id"], row["value"]) in reserved
        and reserved[(row["rule_id"], row["value"])] != row["record_id"]
    }
    with target.cursor() as cursor:
        for key in sorted(conflicts):
            record = test_records[key]
            if key in original:
                raise RuntimeError(
                    "Number conflict involves a shared record; manual resolution required"
                )
            value = (
                "TEST-"
                + record["number"][:100]
                + "-"
                + hashlib.sha256(key.encode()).hexdigest()[:8]
            )
            cursor.execute(
                "UPDATE crm_entity_records SET number=%s, revision=revision+1 WHERE id=%s AND number=%s",
                (value, key, record["number"]),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Concurrent renumbering; retry")
            cursor.execute(
                "UPDATE crm_entity_number_values SET value=%s WHERE record_id=%s",
                (value, key),
            )
        source_sequences = {
            (row["workspace_id"], row["sequence_id"])
            for row in source_issues.values()
            if row["project_id"] is None
        }
        test_issues = rows(target, "issues", "id")
        numeric = 0
        for key, row in test_issues.items():
            if (
                key not in source_issues
                and row["project_id"] is None
                and (row["workspace_id"], row["sequence_id"]) in source_sequences
            ):
                candidate = 1500000000 + int(
                    hashlib.sha256(key.encode()).hexdigest()[:7], 16
                )
                cursor.execute(
                    "UPDATE issues SET sequence_id=%s WHERE id=%s AND sequence_id=%s",
                    (candidate, key, row["sequence_id"]),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("Concurrent issue renumbering; retry")
                cursor.execute(
                    "UPDATE issue_sequences SET sequence=%s WHERE issue_id=%s",
                    (candidate, key),
                )
                numeric += 1
    return len(conflicts) + numeric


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
        report["native_identities_matched"] = prepare_native_identities(
            source, target, source_tables
        )
        if config.get("renumber_test_conflicts"):
            report["test_numbers_namespaced"] = renumber_test_conflicts(
                source, target, source_tables
            )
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
                if (
                    table == "crm_entity_number_values"
                    and existing is None
                    and any(
                        row["rule_id"] == record["rule_id"]
                        and row["record_id"] == record["record_id"]
                        and row["value"] == record["value"]
                        for row in destination.values()
                    )
                ):
                    continue  # The identical logical reservation already exists under a test ID.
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

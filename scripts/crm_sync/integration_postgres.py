import json, os, subprocess, sys, tempfile, uuid
from pathlib import Path

root = Path.cwd()
import psycopg as psycopg2
from psycopg import sql

control = psycopg2.connect(os.environ["CRM_SYNC_TEST_DSN"])
control.autocommit = True
names = [
    "crm_sync_" + side + "_" + uuid.uuid4().hex[:8] for side in ["source", "target"]
]
try:
    for name in names:
        with control.cursor() as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    connections = [
        psycopg2.connect(**{**control.info.get_parameters(), "dbname": name})
        for name in names
    ]
    for connection in connections:
        with connection.cursor() as c:
            c.execute(
                "CREATE TABLE records (id serial PRIMARY KEY, title text UNIQUE, data jsonb); INSERT INTO records(title,data) VALUES ('one','{\"a\":1,\"b\":1}')"
            )
            c.execute(
                "CREATE TABLE memberships (id serial PRIMARY KEY, record_id integer REFERENCES records(id), UNIQUE(record_id))"
            )
            c.execute(
                "INSERT INTO memberships(id,record_id) VALUES(%s,1)",
                (1 if connection is connections[0] else 9,),
            )
        connection.commit()
    source, target = connections
    with tempfile.TemporaryDirectory(prefix="crm-sync-integration-") as directory:
        config = Path(directory) / "config.json"
        config.write_text(
            json.dumps(
                {
                    "source": source.info.dsn,
                    "target": target.info.dsn,
                    "state": str(Path(directory) / "baseline.db"),
                    "report": str(Path(directory) / "report.json"),
                }
            )
        )
        env = {**os.environ, "CRM_SYNC_CONFIG": str(config)}

        def run(ok=True):
            r = subprocess.run(
                [sys.executable, str(root / "scripts/crm_sync/sync.py")],
                env=env,
                capture_output=True,
                text=True,
            )
            assert (r.returncode == 0) == ok, (r.stdout, r.stderr)

        run()
        with source.cursor() as c:
            c.execute(
                "UPDATE records SET data='{\"a\":2,\"b\":1}' WHERE id=1; INSERT INTO records(title,data) VALUES ('two','{}')"
            )
        source.commit()
        with target.cursor() as c:
            c.execute(
                "UPDATE records SET data='{\"a\":1,\"b\":3}' WHERE id=1; INSERT INTO records(id,title,data) VALUES (50,'test-only','{}')"
            )
        target.commit()
        run()
        with target.cursor() as c:
            c.execute("SELECT data FROM records WHERE id=1")
            assert c.fetchone()[0] == {"a": 2, "b": 3}
            c.execute("SELECT count(*) FROM records")
            assert c.fetchone()[0] == 3
            c.execute(
                "INSERT INTO records(title,data) VALUES ('next-test','{}') RETURNING id"
            )
            assert c.fetchone()[0] > 50
        target.commit()
        with source.cursor() as c:
            c.execute(
                'UPDATE records SET data=\'{"a":4,"b":1}\' WHERE id=1; DELETE FROM records WHERE id=2'
            )
        source.commit()
        with target.cursor() as c:
            c.execute('UPDATE records SET data=\'{"a":5,"b":3}\' WHERE id=1')
        target.commit()
        run()
        with target.cursor() as c:
            c.execute("SELECT data FROM records WHERE id=1")
            assert c.fetchone()[0] == {"a": 5, "b": 3}
            c.execute("SELECT count(*) FROM records WHERE id=2")
            assert c.fetchone()[0] == 1
        target.commit()
        with source.cursor() as c:
            c.execute("INSERT INTO records(id,title,data) VALUES (60,'test-only','{}')")
        source.commit()
        run(ok=False)
        with target.cursor() as c:
            c.execute("SELECT count(*) FROM records WHERE id=60")
            assert c.fetchone()[0] == 0
        target.commit()
        print(
            "SYNC_INTEGRATION_PASSED: independent JSON edits, inserts, sequence safety, conflicts, deletion retention, atomic rollback"
        )
    sys.path.insert(0, str(root / "scripts/crm_sync"))
    import sync

    keys = [str(uuid.uuid4()) for _ in range(13)]
    (
        workspace,
        source_type,
        test_type,
        common_native,
        source_native,
        test_native,
        source_common,
        test_common,
        source_record,
        test_record,
        rule,
        source_reservation,
        test_reservation,
    ) = keys
    for connection, type_id in [(source, source_type), (target, test_type)]:
        with connection.cursor() as c:
            c.execute(
                "CREATE TABLE crm_entity_types(id uuid PRIMARY KEY, workspace_id uuid, code text, deleted_at timestamptz); CREATE TABLE crm_entity_records(id uuid PRIMARY KEY,entity_id uuid,source_id uuid,number text,revision integer DEFAULT 1,UNIQUE(entity_id,number)); CREATE TABLE crm_entity_number_values(id uuid PRIMARY KEY,rule_id uuid,record_id uuid,value text,UNIQUE(rule_id,value)); CREATE TABLE issues(id uuid PRIMARY KEY,workspace_id uuid,project_id uuid,sequence_id integer,UNIQUE(workspace_id,sequence_id)); CREATE TABLE issue_sequences(issue_id uuid,sequence bigint)"
            )
            c.execute(
                "INSERT INTO crm_entity_types VALUES(%s,%s,'ticket',NULL)",
                (type_id, workspace),
            )
        connection.commit()
    for connection, type_id, common, record, native, reservation in [
        (
            source,
            source_type,
            source_common,
            source_record,
            source_native,
            source_reservation,
        ),
        (target, test_type, test_common, test_record, test_native, test_reservation),
    ]:
        with connection.cursor() as c:
            c.execute(
                "INSERT INTO crm_entity_records(id,entity_id,source_id,number) VALUES(%s,%s,%s,'T1'),(%s,%s,%s,'T2')",
                (common, type_id, common_native, record, type_id, native),
            )
            c.execute(
                "INSERT INTO crm_entity_number_values VALUES(%s,%s,%s,'T2')",
                (reservation, rule, record),
            )
            c.execute(
                "INSERT INTO issues VALUES(%s,%s,NULL,1),(%s,%s,NULL,2)",
                (common_native, workspace, native, workspace),
            )
            c.execute("INSERT INTO issue_sequences VALUES(%s,2)", (native,))
        connection.commit()
    nameset = {
        "crm_entity_types",
        "crm_entity_records",
        "crm_entity_number_values",
        "issues",
        "issue_sequences",
    }
    assert sync.prepare_native_identities(source, target, nameset) == 2
    assert sync.SOURCE_IDENTITIES[source_type] == test_type
    assert sync.SOURCE_IDENTITIES[source_common] == test_common
    assert sync.renumber_test_conflicts(source, target, nameset) == 2
    with target.cursor() as c:
        c.execute("SELECT number FROM crm_entity_records WHERE id=%s", (test_record,))
        assert c.fetchone()[0].startswith("TEST-T2-")
        c.execute("SELECT number FROM crm_entity_records WHERE id=%s", (test_common,))
        assert c.fetchone()[0] == "T1"
        c.execute("SELECT sequence_id FROM issues WHERE id=%s", (test_native,))
        assert c.fetchone()[0] >= 1500000000
    target.rollback()
    source.rollback()
    print(
        "SYNC_IDENTITY_AND_RENUMBER_PASSED: shared native identity retained, only test-only collisions namespaced"
    )
    for connection in connections:
        connection.close()
finally:
    for name in names:
        with control.cursor() as c:
            c.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )
    control.close()

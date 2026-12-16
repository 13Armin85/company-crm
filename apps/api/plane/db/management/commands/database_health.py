"""Bounded, read-only PostgreSQL storage and maintenance diagnostics."""

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connections


class Command(BaseCommand):
    help = "Report database/table/index sizes and autovacuum statistics without changing data."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--limit", type=int, default=20)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 100:
            raise CommandError("--limit must be between 1 and 100.")
        connection = connections[options["database"]]
        if connection.vendor != "postgresql":
            raise CommandError("database_health requires PostgreSQL.")
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_database() AS database, pg_database_size(current_database()) AS bytes,
                       numbackends AS connections, blks_hit, blks_read, stats_reset
                  FROM pg_stat_database WHERE datname = current_database()
            """)
            database = self.rows(cursor)[0]
            cursor.execute(
                """
                SELECT schemaname, relname, pg_total_relation_size(relid) AS total_bytes,
                       pg_table_size(relid) AS table_bytes, pg_indexes_size(relid) AS index_bytes,
                       n_live_tup AS estimated_live_rows, n_dead_tup AS estimated_dead_rows,
                       last_autovacuum, last_autoanalyze, seq_scan, idx_scan
                  FROM pg_stat_user_tables
                 ORDER BY pg_total_relation_size(relid) DESC, schemaname, relname LIMIT %s
            """,
                [limit],
            )
            tables = self.rows(cursor)
            cursor.execute(
                """
                SELECT schemaname, relname, indexrelname, pg_relation_size(indexrelid) AS bytes,
                       idx_scan, idx_tup_read, idx_tup_fetch
                  FROM pg_stat_user_indexes
                 ORDER BY pg_relation_size(indexrelid) DESC, schemaname, indexrelname LIMIT %s
            """,
                [limit],
            )
            indexes = self.rows(cursor)
        self.stdout.write(
            json.dumps(
                {
                    "database": database,
                    "tables": tables,
                    "indexes": indexes,
                    "notes": [
                        "Row counts are PostgreSQL estimates; index usage is measured since stats_reset.",
                        "This command does not delete records, rebuild indexes, or run VACUUM.",
                    ],
                },
                ensure_ascii=False,
                default=str,
            )
        )

    @staticmethod
    def rows(cursor):
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

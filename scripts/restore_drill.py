#!/usr/bin/env python3
"""Prove the newest backup can be restored, without touching the live data.

    python scripts/restore_drill.py
    python scripts/restore_drill.py <backup file> --into vextro_test_db --keep

Restores the backup into a scratch database (default ``vextro_test_db``,
which the test suite drops and rebuilds on every run), then compares the
row count of every table in the scratch copy with the live database and
reports how long the restore took. Afterwards the restored tables are
dropped again unless ``--keep`` is given. The live database named in
``backend/.env`` is only read, never written; the script refuses to use it
as the scratch target.

Counts in the live database keep moving while crawls run, so the drill
passes when every table of the backup came back and none came back empty
that has rows in the live database.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import psycopg

from db_backup import BackupError, backups_of, verify_backup
from db_tools import (
    DEFAULT_BACKUP_DIR,
    ENV_FILE,
    ConfigurationError,
    DatabaseTarget,
    configuration,
    database_target,
    find_tool,
)


def table_counts(target: DatabaseTarget) -> dict[str, int]:
    with psycopg.connect(
        host=target.host, port=target.port, dbname=target.name,
        user=target.user, password=target.password,
    ) as connection:
        tables = [
            row[0]
            for row in connection.execute(
                "select tablename from pg_tables where schemaname = 'public' order by 1"
            )
        ]
        return {
            table: connection.execute(f'select count(*) from public."{table}"').fetchone()[0]
            for table in tables
        }


def schema_version(target: DatabaseTarget) -> str | None:
    with psycopg.connect(
        host=target.host, port=target.port, dbname=target.name,
        user=target.user, password=target.password,
    ) as connection:
        row = connection.execute("select version_num from alembic_version").fetchone()
        return row[0] if row else None


def drop_tables(target: DatabaseTarget) -> None:
    with psycopg.connect(
        host=target.host, port=target.port, dbname=target.name,
        user=target.user, password=target.password, autocommit=True,
    ) as connection:
        tables = [
            row[0]
            for row in connection.execute(
                "select tablename from pg_tables where schemaname = 'public' and tableowner = current_user"
            )
        ]
        for table in tables:
            connection.execute(f'drop table if exists public."{table}" cascade')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Restore the newest backup into a scratch database and check it.")
    parser.add_argument("backup", nargs="?", help="backup file (default: the newest of the live database)")
    parser.add_argument("--into", default="vextro_test_db", help="scratch database (default: vextro_test_db)")
    parser.add_argument("--keep", action="store_true", help="leave the restored tables in the scratch database")
    parser.add_argument("--backup-dir", help="where backups are kept (default: backups/, or BACKUP_DIR)")
    parser.add_argument("--pg-bin", help="directory holding pg_restore (default: PATH, or PG_BIN_DIR)")
    parser.add_argument("--env-file", default=str(ENV_FILE))
    arguments = parser.parse_args(argv)

    values = configuration(Path(arguments.env_file))
    try:
        live = database_target(values)
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 1
    if arguments.into == live.name:
        print(f"Refusing: {live.name} is the live database.", file=sys.stderr)
        return 1
    scratch = DatabaseTarget(live.host, live.port, arguments.into, live.user, live.password)

    backup_dir = Path(arguments.backup_dir or values.get("BACKUP_DIR") or DEFAULT_BACKUP_DIR)
    if arguments.backup:
        backup = Path(arguments.backup)
    else:
        available = backups_of(backup_dir, live.name)
        if not available:
            print(f"No backup of {live.name} in {backup_dir}.", file=sys.stderr)
            return 1
        backup = available[0]

    try:
        pg_restore = find_tool("pg_restore", arguments.pg_bin or values.get("PG_BIN_DIR") or None)
        archived_tables = verify_backup(backup, live, pg_restore, subprocess.run)
        print(f"Backup: {backup.name} ({backup.stat().st_size / 1e6:.1f} MB, {archived_tables} tables with data)")
        print(f"Restoring into {scratch.name} ...")
        started = time.perf_counter()
        restore = subprocess.run(
            [
                pg_restore, *scratch.connection_arguments(), "--dbname", scratch.name,
                "--clean", "--if-exists", "--no-owner", "--no-privileges",
                "--single-transaction", str(backup),
            ],
            env=scratch.environment(), capture_output=True, text=True,
        )
        seconds = time.perf_counter() - started
        if restore.returncode != 0:
            raise BackupError(f"pg_restore failed: {restore.stderr.strip()[:400]}")

        restored, current = table_counts(scratch), table_counts(live)
        restored_version, live_version = schema_version(scratch), schema_version(live)
    except (BackupError, OSError, psycopg.Error) as error:
        print(f"Drill FAILED: {error}", file=sys.stderr)
        return 1

    missing = sorted(set(current) - set(restored))
    newer = []
    if missing and restored_version != live_version:
        # Tables a migration added after the backup was taken; the restore
        # instructions end with `alembic upgrade head`, which adds them.
        newer, missing = missing, []
    empty = sorted(t for t, n in restored.items() if n == 0 and current.get(t, 0) > 0)
    print(f"Restore took {seconds:.1f} s.\n")
    print(f"{'table':34} {'restored':>10} {'live now':>10}")
    for table in sorted(current):
        print(f"{table:34} {restored.get(table, '-')!s:>10} {current[table]:>10}")

    print(f"\nSchema version: backup {restored_version}, live {live_version}.")
    if newer:
        print(f"Added by migrations after this backup (alembic upgrade head adds them): {', '.join(newer)}")

    if not arguments.keep:
        drop_tables(scratch)
        print(f"\nRestored tables dropped from {scratch.name}.")

    if missing or empty:
        print(f"\nDrill FAILED. Missing tables: {missing or 'none'}; came back empty: {empty or 'none'}.")
        return 1
    print(f"\nDrill PASSED: all {len(restored)} tables restored; none empty that has live rows.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

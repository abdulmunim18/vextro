"""Inspect the VEXTRO schema and, when credentials exist, the live database.

A missing password is reported as not connected. It is not reported as zero
users or zero interactions.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Mapping

from personalization.schema import (
    ABSENT_EVENT_TABLES,
    CATALOG_TABLES,
    RELATED_BUT_DIFFERENT,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = REPO_ROOT / "backend" / "app" / "models"
PSQL = Path(r"C:\Program Files\PostgreSQL\16\bin\psql.exe")
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def model_table_names(models_dir: Path = MODELS_DIR) -> list[str]:
    """Read table names from the model files without opening a connection."""

    names: set[str] = set()
    for path in sorted(models_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__tablename__":
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        names.add(node.value.value)
            if (
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "Table"
                and node.value.args
                and isinstance(node.value.args[0], ast.Constant)
                and isinstance(node.value.args[0].value, str)
            ):
                names.add(node.value.args[0].value)
    return sorted(names)


def schema_inventory(table_names: list[str] | None = None) -> dict[str, object]:
    """Compare the requested personalization data with the model files."""

    present = set(table_names if table_names is not None else model_table_names())
    catalog = {
        field: {"table": table, "defined": table in present}
        for field, table in CATALOG_TABLES.items()
    }
    absent = [name for name in ABSENT_EVENT_TABLES if name not in present]
    unexpected = [name for name in ABSENT_EVENT_TABLES if name in present]
    related = {
        table: {"defined": table in present, "meaning": meaning}
        for table, meaning in RELATED_BUT_DIFFERENT.items()
    }
    return {
        "model_tables": sorted(present),
        "catalog": catalog,
        "absent_event_tables": absent,
        "event_tables_found": unexpected,
        "related_tables": related,
        "consumer_events_available": len(unexpected) > 0,
    }


def live_database_status(environ: Mapping[str, str] | None = None) -> dict[str, object]:
    """Count rows only when a password is supplied. Never invent the counts."""

    environment = os.environ if environ is None else environ
    password = environment.get("DB_PASSWORD", "")
    if not password:
        return {
            "connected": False,
            "reason": "DB_PASSWORD is not set. backend/.env is not in this workspace.",
            "row_counts": None,
        }
    if not PSQL.is_file():
        return {
            "connected": False,
            "reason": "psql was not found, so the live database was not queried.",
            "row_counts": None,
        }
    host = environment.get("DB_HOST", "127.0.0.1")
    port = environment.get("DB_PORT", "5432")
    database = environment.get("DB_NAME", "vextro_db")
    user = environment.get("DB_USER", "vextro_app")
    child_environment = os.environ.copy()
    child_environment["PGPASSWORD"] = password
    completed = subprocess.run(
        [
            str(PSQL),
            "-h",
            host,
            "-p",
            port,
            "-U",
            user,
            "-d",
            database,
            "-v",
            "ON_ERROR_STOP=1",
            "-At",
            "-c",
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name;",
        ],
        env=child_environment,
        check=False,
        capture_output=True,
        text=True,
    )
    error = completed.stderr.replace(password, "[redacted]").strip()
    if completed.returncode != 0:
        return {
            "connected": False,
            "reason": error or "The database connection failed.",
            "row_counts": None,
        }
    tables = [line for line in completed.stdout.splitlines() if line]
    return {
        "connected": True,
        "database": database,
        "tables": tables,
        "row_counts": _row_counts(tables, host, port, user, database, child_environment, password),
    }


def inspect_personalization_data(environ: Mapping[str, str] | None = None) -> dict[str, object]:
    """Combine the model inventory with the live connection result."""

    inventory = schema_inventory()
    database = live_database_status(environ)
    return {
        "schema": inventory,
        "database": database,
        "interaction_counts": None
        if not database["connected"]
        else "Row counts are present only for tables that were queried.",
    }


def write_inspection(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _row_counts(
    tables: list[str],
    host: str,
    port: str,
    user: str,
    database: str,
    environment: dict[str, str],
    password: str,
) -> dict[str, int]:
    wanted = [
        table
        for table in (
            *CATALOG_TABLES.values(),
            *RELATED_BUT_DIFFERENT,
        )
        if table in tables and IDENTIFIER.fullmatch(table)
    ]
    if not wanted:
        return {}
    query = " UNION ALL ".join(
        f"SELECT '{table}' AS table_name, COUNT(*) FROM {table}" for table in wanted
    )
    completed = subprocess.run(
        [
            str(PSQL),
            "-h",
            host,
            "-p",
            port,
            "-U",
            user,
            "-d",
            database,
            "-v",
            "ON_ERROR_STOP=1",
            "-At",
            "-F",
            ",",
            "-c",
            query + ";",
        ],
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        message = completed.stderr.replace(password, "[redacted]").strip()
        raise RuntimeError(message or "Row counts could not be read.")
    counts: dict[str, int] = {}
    for line in completed.stdout.splitlines():
        if not line:
            continue
        table_name, count = line.split(",", 1)
        counts[table_name] = int(count)
    return counts

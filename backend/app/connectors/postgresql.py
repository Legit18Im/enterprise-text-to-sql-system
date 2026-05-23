"""
PostgreSQL connector for CSV query execution — Phase 4.

CSV tables are materialised inside the app's own PostgreSQL database.
This connector uses the existing SQLAlchemy engine (no new credentials
needed), making it zero-config for CSV queries.

Unlike the MSSQL connector (which opens a separate pyodbc connection),
this module borrows the engine from app.db.database so it participates in
the same connection pool.
"""

import decimal
from datetime import datetime, date
from typing import Any

from sqlalchemy import text

from app.db.database import engine


def execute_csv_query(
    sql: str,
    max_rows: int = 500,
    timeout_seconds: int = 30,
) -> tuple[list[dict[str, Any]], int]:
    """
    Execute a validated SELECT query against the app's PostgreSQL database.

    Args:
        sql:             A pre-validated SQL string that references only CSV tables.
        max_rows:        Hard cap on rows returned.
        timeout_seconds: Statement-level timeout injected via SET LOCAL.

    Returns:
        (rows, row_count) — rows is a list of {column_name: value} dicts
        with all values converted to JSON-safe Python primitives.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: on connection or query failure (caller handles).
    """
    with engine.connect() as conn:
        # Set a per-statement timeout to prevent runaway CSV scans
        conn.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds}s'"))

        result = conn.execute(text(sql))
        columns = list(result.keys())
        raw_rows = result.fetchmany(max_rows)

    rows = [
        {col: _to_json_safe(val) for col, val in zip(columns, row)}
        for row in raw_rows
    ]
    return rows, len(rows)


def _to_json_safe(value: Any) -> Any:
    """Convert PostgreSQL-returned values to JSON-serialisable Python primitives."""
    if value is None:
        return None
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, bool):   # must come before int
        return value
    if isinstance(value, (int, float, str)):
        return value
    return str(value)

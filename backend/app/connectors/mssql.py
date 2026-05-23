"""
MSSQL connector using pyodbc.

Responsibilities:
- Build ODBC connection strings
- Test reachability of a database
- Extract full schema information (tables, columns, PKs, FKs)
"""

import time
import decimal
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Any, Optional

try:
    import pyodbc
except ImportError:  # pragma: no cover
    pyodbc = None  # type: ignore

DEFAULT_DRIVER = "ODBC Driver 18 for SQL Server"

# ── Data classes returned by this module (no ORM dependency) ─────────────────

@dataclass
class ColumnInfo:
    column_name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool = False
    is_foreign_key: bool = False
    referenced_table: Optional[str] = None
    referenced_column: Optional[str] = None
    max_length: Optional[int] = None
    numeric_precision: Optional[int] = None
    column_default: Optional[str] = None
    ordinal_position: int = 0


@dataclass
class TableInfo:
    schema_name: str
    table_name: str
    columns: list[ColumnInfo] = field(default_factory=list)


@dataclass
class SchemaInfo:
    tables: list[TableInfo] = field(default_factory=list)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _build_server_string(host: str, port: int) -> str:
    """
    Build the ODBC SERVER= value correctly for all MSSQL connection topologies.

    Rules:
        1. Named instance  → "host\\INSTANCE"  (backslash present)
           SQL Server resolves the instance via the Browser service.
           Adding an explicit port is invalid and causes connection failures.

        2. Standard TCP   → "host,port"
           ODBC uses comma-separated host,port (NOT colon — that is PostgreSQL).

        3. host already encodes port as "host:port" (some UIs send this)
           → split on ":" and rebuild as "host,port".
    """
    host = (host or "").strip()
    if not host:
        raise ValueError("MSSQL host must not be empty.")

    # Case 1: named instance — never append a port
    if "\\" in host:
        return host

    # Case 2: caller already embedded port as "host:port"
    if ":" in host:
        parts = host.split(":", 1)
        return f"{parts[0].strip()},{parts[1].strip()}"

    # Case 3: plain host + explicit port
    if port and 1 <= port <= 65535:
        return f"{host},{port}"

    # Fallback: host only — driver defaults to 1433
    return host


def _build_conn_str(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    driver: Optional[str] = None,
) -> str:
    """
    Build a pyodbc connection string for MSSQL / ODBC Driver 17 & 18.

    ODBC Driver 18 forces encryption by default.  On local/dev SQL Server
    instances this causes 'SSL Provider: [error:0A000086]' because the server
    uses a self-signed certificate.  Setting Encrypt=no disables mandatory
    TLS negotiation; TrustServerCertificate=yes is kept as a fallback for
    environments that DO use encryption.
    """
    drv = (driver or DEFAULT_DRIVER).strip()
    database = (database or "").strip()
    username = (username or "").strip()

    if not database:
        raise ValueError("MSSQL database name must not be empty.")
    if not username:
        raise ValueError("MSSQL username must not be empty.")

    server = _build_server_string(host, port)

    return (
        f"DRIVER={{{drv}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={username};"
        f"PWD={password};"
        "Encrypt=no;"
        "TrustServerCertificate=yes;"
        "Connection Timeout=15;"
    )


def _get_connection(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    driver: Optional[str] = None,
):
    if pyodbc is None:
        raise RuntimeError(
            "pyodbc is not installed. Add it to requirements.txt and "
            "install the ODBC driver on this machine."
        )
    conn_str = _build_conn_str(host, port, database, username, password, driver)
    return pyodbc.connect(conn_str, autocommit=True)


# ── Public API ────────────────────────────────────────────────────────────────

def test_connection(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    driver: Optional[str] = None,
) -> dict:
    """
    Attempt to connect and run SELECT 1.
    Returns {"success": bool, "message": str, "latency_ms": float | None}.
    """
    start = time.monotonic()
    try:
        conn = _get_connection(host, port, database, username, password, driver)
        conn.execute("SELECT 1")
        conn.close()
        latency_ms = round((time.monotonic() - start) * 1000, 2)
        return {"success": True, "message": "Connection successful", "latency_ms": latency_ms}
    except Exception as exc:
        return {"success": False, "message": str(exc), "latency_ms": None}


def fetch_schema(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    driver: Optional[str] = None,
) -> SchemaInfo:
    """
    Extract all base tables with their columns, primary keys, and foreign keys.
    """
    conn = _get_connection(host, port, database, username, password, driver)
    cursor = conn.cursor()

    # ── 1. Primary key columns ────────────────────────────────────────────────
    cursor.execute(_SQL_PRIMARY_KEYS)
    pk_set: set[tuple] = {
        (row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME)
        for row in cursor.fetchall()
    }

    # ── 2. Foreign key columns ────────────────────────────────────────────────
    cursor.execute(_SQL_FOREIGN_KEYS)
    fk_map: dict[tuple, tuple] = {}   # (schema, table, col) → (ref_table, ref_col)
    for row in cursor.fetchall():
        fk_map[(row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME)] = (
            row.REFERENCED_TABLE,
            row.REFERENCED_COLUMN,
        )

    # ── 3. Columns ────────────────────────────────────────────────────────────
    cursor.execute(_SQL_COLUMNS)
    columns_by_table: dict[tuple, list[ColumnInfo]] = {}
    for row in cursor.fetchall():
        key = (row.TABLE_SCHEMA, row.TABLE_NAME)
        col = ColumnInfo(
            column_name=row.COLUMN_NAME,
            data_type=row.DATA_TYPE,
            is_nullable=(row.IS_NULLABLE.upper() == "YES"),
            is_primary_key=(row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME) in pk_set,
            is_foreign_key=(row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME) in fk_map,
            referenced_table=fk_map.get(
                (row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME), (None, None)
            )[0],
            referenced_column=fk_map.get(
                (row.TABLE_SCHEMA, row.TABLE_NAME, row.COLUMN_NAME), (None, None)
            )[1],
            max_length=row.CHARACTER_MAXIMUM_LENGTH,
            numeric_precision=row.NUMERIC_PRECISION,
            column_default=row.COLUMN_DEFAULT,
            ordinal_position=row.ORDINAL_POSITION,
        )
        columns_by_table.setdefault(key, []).append(col)

    # ── 4. Tables ─────────────────────────────────────────────────────────────
    cursor.execute(_SQL_TABLES)
    tables: list[TableInfo] = []
    for row in cursor.fetchall():
        key = (row.TABLE_SCHEMA, row.TABLE_NAME)
        tables.append(
            TableInfo(
                schema_name=row.TABLE_SCHEMA,
                table_name=row.TABLE_NAME,
                columns=columns_by_table.get(key, []),
            )
        )

    cursor.close()
    conn.close()
    return SchemaInfo(tables=tables)


def execute_query(
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    sql: str,
    driver: Optional[str] = None,
    max_rows: int = 500,
    timeout: int = 30,
) -> tuple[list[dict[str, Any]], int]:
    """
    Execute a validated SQL SELECT query and return serialised rows.

    Args:
        sql:      A pre-validated SQL string.
        max_rows: Hard cap on rows fetched (prevents accidental full-table dumps).
        timeout:  Per-query timeout in seconds.

    Returns:
        (rows, row_count) where rows is a list of column-name → value dicts
        with all values converted to JSON-safe Python primitives.

    Raises:
        RuntimeError: if pyodbc is not installed.
        pyodbc.Error: on connection or query failure (caller handles).
    """
    conn = _get_connection(host, port, database, username, password, driver)
    conn.timeout = timeout  # pyodbc: timeout is on connection, not cursor
    cursor = conn.cursor()

    try:
        cursor.execute(sql)
        columns = [col[0] for col in cursor.description]
        raw_rows = cursor.fetchmany(max_rows)
        rows = [
            {col: _to_json_safe(val) for col, val in zip(columns, row)}
            for row in raw_rows
        ]
        return rows, len(rows)
    finally:
        cursor.close()
        conn.close()


def _to_json_safe(value: Any) -> Any:
    """Convert pyodbc-returned values to JSON-serialisable Python primitives."""
    if value is None:
        return None
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    # bool must come before int (bool is a subclass of int)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, str)):
        return value
    # Fallback: let callers decide — stringify unknown types
    return str(value)


# ── SQL templates ─────────────────────────────────────────────────────────────

_SQL_TABLES = """
SELECT TABLE_SCHEMA, TABLE_NAME
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_TYPE = 'BASE TABLE'
ORDER BY TABLE_SCHEMA, TABLE_NAME
"""

_SQL_COLUMNS = """
SELECT
    TABLE_SCHEMA,
    TABLE_NAME,
    COLUMN_NAME,
    DATA_TYPE,
    IS_NULLABLE,
    CHARACTER_MAXIMUM_LENGTH,
    NUMERIC_PRECISION,
    COLUMN_DEFAULT,
    ORDINAL_POSITION
FROM INFORMATION_SCHEMA.COLUMNS
ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION
"""

_SQL_PRIMARY_KEYS = """
SELECT
    kcu.TABLE_SCHEMA,
    kcu.TABLE_NAME,
    kcu.COLUMN_NAME
FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
    ON  kcu.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
    AND kcu.TABLE_SCHEMA    = tc.TABLE_SCHEMA
WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
"""

_SQL_FOREIGN_KEYS = """
SELECT
    fk.TABLE_SCHEMA,
    fk.TABLE_NAME,
    fk.COLUMN_NAME,
    pk.TABLE_NAME  AS REFERENCED_TABLE,
    pk.COLUMN_NAME AS REFERENCED_COLUMN
FROM INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rc
JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE fk
    ON rc.CONSTRAINT_NAME        = fk.CONSTRAINT_NAME
JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE pk
    ON rc.UNIQUE_CONSTRAINT_NAME = pk.CONSTRAINT_NAME
"""

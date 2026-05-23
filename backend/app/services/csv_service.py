"""
CSV service — Phase 4.

Responsibilities:
  - Parse uploaded CSV/XLSX files with pandas.
  - Materialise them as PostgreSQL tables (prefixed csv_u{user_id}_).
  - Persist metadata to the csv_tables DB table.
  - Build schema context strings for the SQL generation prompt.
  - Drop CSV tables and remove metadata on delete.
  - Map pandas dtypes to PostgreSQL types.

Table naming: csv_u{user_id}_{uuid[:10]}
This keeps tables user-scoped, short, and collision-free across uploads.
"""

import hashlib
import json
import logging
import uuid
from io import BytesIO
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.db.models import CsvTable
from app.db.database import engine

logger = logging.getLogger("parseqri.csv")

# ── Dtype mapping ─────────────────────────────────────────────────────────────

_PANDAS_TO_PG: dict[str, str] = {
    "int64":          "BIGINT",
    "int32":          "INTEGER",
    "float64":        "DOUBLE PRECISION",
    "float32":        "REAL",
    "bool":           "BOOLEAN",
    "datetime64[ns]": "TIMESTAMP",
    "object":         "TEXT",
    "string":         "TEXT",
    "category":       "TEXT",
}

_MAX_ROWS_UPLOAD = 200_000
_MAX_COLS_UPLOAD = 300


# ── Public API ────────────────────────────────────────────────────────────────

def upload_csv(
    db: Session,
    user_id: int,
    file_bytes: bytes,
    original_filename: str,
) -> CsvTable:
    """
    Parse, validate, persist to PostgreSQL, and register a CSV/XLSX upload.

    Returns the created CsvTable ORM record.
    Raises HTTP 400 / 413 / 422 on bad input.
    """
    # ── Parse ─────────────────────────────────────────────────────────────────
    df = _parse_file(file_bytes, original_filename)
    _validate_dimensions(df)

    file_hash = hashlib.sha256(file_bytes).hexdigest()

    # ── Check for duplicate upload (same file, same user) ─────────────────────
    existing = (
        db.query(CsvTable)
        .filter(CsvTable.user_id == user_id, CsvTable.file_hash == file_hash,
                CsvTable.is_active.is_(True))
        .first()
    )
    if existing:
        logger.info(
            f"[CSV] duplicate file hash={file_hash[:12]} "
            f"returning existing table={existing.table_name}"
        )
        return existing

    # ── Build column definitions ───────────────────────────────────────────────
    col_defs = _build_col_defs(df)

    # ── Create PostgreSQL table ───────────────────────────────────────────────
    table_name = _generate_table_name(user_id)
    _create_pg_table(table_name, col_defs)
    row_count = _insert_rows(table_name, df)

    # ── Persist metadata ──────────────────────────────────────────────────────
    record = CsvTable(
        user_id=user_id,
        table_name=table_name,
        original_filename=original_filename,
        file_hash=file_hash,
        row_count=row_count,
        column_count=len(col_defs),
        column_definitions=json.dumps(col_defs),
        is_active=True,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    logger.info(
        f"[CSV] uploaded table={table_name} "
        f"rows={row_count} cols={len(col_defs)}"
    )
    return record


def list_csv_tables(db: Session, user_id: int) -> list[CsvTable]:
    return (
        db.query(CsvTable)
        .filter(CsvTable.user_id == user_id, CsvTable.is_active.is_(True))
        .order_by(CsvTable.created_at.desc())
        .all()
    )


def get_csv_table(db: Session, csv_table_id: int, user_id: int) -> CsvTable:
    record = (
        db.query(CsvTable)
        .filter(CsvTable.id == csv_table_id, CsvTable.user_id == user_id,
                CsvTable.is_active.is_(True))
        .first()
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CSV table {csv_table_id} not found.",
        )
    return record


def delete_csv_table(db: Session, csv_table_id: int, user_id: int) -> None:
    """Soft-delete the metadata record and DROP the PostgreSQL table."""
    record = get_csv_table(db, csv_table_id, user_id)
    _drop_pg_table(record.table_name)
    record.is_active = False
    db.commit()
    logger.info(f"[CSV] deleted table={record.table_name}")


def build_schema_context(csv_table: CsvTable) -> str:
    """
    Build a prompt-ready schema description from CsvTable metadata.
    Same format as the MSSQL extractor documents so the LLM prompt is consistent.
    """
    col_defs: list[dict] = json.loads(csv_table.column_definitions)
    lines = [
        f"Table: {csv_table.table_name}",
        f"Source: {csv_table.original_filename}",
        "Columns:",
    ]
    for col in col_defs:
        nullable = "" if col.get("nullable", True) else " [NOT NULL]"
        lines.append(f"  - {col['name']}: {col['type']}{nullable}")
    return "\n".join(lines)


def build_schema_tables(csv_table: CsvTable) -> dict[str, set[str]]:
    """
    Return {table_name: {col_names}} for the CSV table.
    Passed to SQLValidationAgent so column/table checks work.
    """
    col_defs: list[dict] = json.loads(csv_table.column_definitions)
    return {
        csv_table.table_name: {col["name"].lower() for col in col_defs}
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _parse_file(file_bytes: bytes, filename: str) -> pd.DataFrame:
    buf = BytesIO(file_bytes)
    fname_lower = filename.lower()
    try:
        if fname_lower.endswith((".xlsx", ".xls")):
            df = pd.read_excel(buf, engine="openpyxl")
        elif fname_lower.endswith(".csv"):
            df = pd.read_csv(buf)
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file type. Upload a .csv, .xlsx, or .xls file.",
            )
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not parse file: {exc}",
        )

    # Sanitise column names to valid SQL identifiers
    df.columns = [_sanitize_col(str(c)) for c in df.columns]
    return df


def _validate_dimensions(df: pd.DataFrame) -> None:
    if df.empty:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The uploaded file is empty.")
    if len(df) > _MAX_ROWS_UPLOAD:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {_MAX_ROWS_UPLOAD:,} row limit ({len(df):,} rows).",
        )
    if len(df.columns) > _MAX_COLS_UPLOAD:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds {_MAX_COLS_UPLOAD} column limit ({len(df.columns)} columns).",
        )


def _build_col_defs(df: pd.DataFrame) -> list[dict[str, Any]]:
    col_defs = []
    for col in df.columns:
        dtype_str = str(df[col].dtype)
        pg_type = _PANDAS_TO_PG.get(dtype_str, "TEXT")
        nullable = bool(df[col].isna().any())
        col_defs.append({"name": col, "type": pg_type, "nullable": nullable})
    return col_defs


def _generate_table_name(user_id: int) -> str:
    unique = uuid.uuid4().hex[:10]
    return f"csv_u{user_id}_{unique}"


def _sanitize_col(name: str) -> str:
    """Make a column name a valid PostgreSQL identifier."""
    import re
    sanitized = re.sub(r"[^\w]", "_", name.strip())
    if sanitized and sanitized[0].isdigit():
        sanitized = "col_" + sanitized
    return sanitized or "col"


def _create_pg_table(table_name: str, col_defs: list[dict]) -> None:
    col_parts = []
    for col in col_defs:
        null_str = "" if col.get("nullable", True) else " NOT NULL"
        col_parts.append(f'"{col["name"]}" {col["type"]}{null_str}')
    ddl = (
        f'CREATE TABLE IF NOT EXISTS "{table_name}" '
        f'({", ".join(col_parts)})'
    )
    with engine.begin() as conn:
        conn.execute(text(ddl))
    logger.debug(f"[CSV] created table={table_name}")


def _insert_rows(table_name: str, df: pd.DataFrame) -> int:
    """Bulk-insert DataFrame rows via pandas to_sql for efficiency."""
    df.to_sql(
        name=table_name,
        con=engine,
        if_exists="replace",   # table was just created, this handles type re-inference
        index=False,
        method="multi",
        chunksize=1000,
    )
    return len(df)


def _drop_pg_table(table_name: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "{table_name}"'))
    logger.debug(f"[CSV] dropped table={table_name}")

"""
JSON Schema Cache — Phase 4.2.

Provides a file-based cache layer that sits in front of both ChromaDB and
PostgreSQL for schema data.  One JSON file per DatabaseConfig:

    data/schema_cache/{db_config_id}.json

File format
───────────
{
  "db_config_id": 1,
  "database_name": "SalesDB",
  "last_updated": "2024-01-15T10:30:00+00:00",
  "tables": {
    "dbo.orders": {
      "columns":      ["order_id", "customer_id", "total_amount"],
      "primary_keys": ["order_id"],
      "foreign_keys": ["customer_id"],
      "column_types": {"order_id": "INT", "customer_id": "INT", "total_amount": "DECIMAL(18)"}
    },
    ...
  }
}

`column_types` is an extension to the base spec (non-breaking) that enables
the cache to reproduce the full ChromaDB document format when used as a
fallback schema context for the LLM prompt.

Roles in the pipeline
─────────────────────
1. Fast `schema_tables` for SQL validation
   `build_schema_tables(cache)` → {table_bare_name: {col_names}}
   Used by supervisor._extract_schema_tables_with_cache() to replace
   ChromaDB metadata parsing.  Contains ALL tables — never filtered.

2. Fallback LLM prompt context
   `build_schema_context(cache, max_tables)` → str
   Produces text in the same format as ChromaDB documents so the LLM
   receives a consistent schema regardless of data source.  Used only when
   ChromaDB returns zero results for the requested db_config.

Public API
──────────
  save_schema_cache(db_config_id, database_name, raw_tables)
  load_schema_cache(db_config_id) -> dict | None
  delete_schema_cache(db_config_id) -> bool
  build_schema_tables(cache) -> dict[str, set[str]]
  build_schema_context(cache, max_tables) -> str
"""

import json
import logging
import os
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings

logger = logging.getLogger("parseqri.schema_cache")

# Each raw_table entry passed to save_schema_cache is a dict produced by
# _table_to_cache_entry() in this module.  It mirrors ColumnInfo fields.
_TableEntry = dict[str, Any]


# ── Path helpers ──────────────────────────────────────────────────────────────

def _cache_dir() -> Path:
    """Return the cache directory Path, creating it on first call."""
    p = Path(settings.SCHEMA_CACHE_DIR)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cache_path(db_config_id: int) -> Path:
    return _cache_dir() / f"{db_config_id}.json"


# ── Internal builder ──────────────────────────────────────────────────────────

def _build_payload(
    db_config_id: int,
    database_name: str,
    raw_tables: list[_TableEntry],
    timestamp: datetime,
) -> dict:
    """Assemble the canonical JSON payload from raw table entries."""
    tables: dict[str, dict] = {}

    for t in raw_tables:
        schema_name = t["schema_name"]
        table_name  = t["table_name"]
        fq_name     = f"{schema_name}.{table_name}"

        columns       = [c["name"] for c in t["columns"]]
        primary_keys  = [c["name"] for c in t["columns"] if c.get("is_pk")]
        foreign_keys  = [c["name"] for c in t["columns"] if c.get("is_fk")]
        column_types  = {c["name"]: c.get("type", "UNKNOWN") for c in t["columns"]}

        tables[fq_name] = {
            "columns":      columns,
            "primary_keys": primary_keys,
            "foreign_keys": foreign_keys,
            "column_types": column_types,
        }

    return {
        "db_config_id":  db_config_id,
        "database_name": database_name,
        "last_updated":  timestamp.isoformat(),
        "tables":        tables,
    }


# ── Public API ────────────────────────────────────────────────────────────────

def save_schema_cache(
    db_config_id: int,
    database_name: str,
    raw_tables: list[_TableEntry],
    timestamp: datetime | None = None,
) -> None:
    """
    Persist the schema to `data/schema_cache/{db_config_id}.json`.

    Uses an atomic write (temp file → os.replace) so a crash mid-write
    never leaves a corrupt cache file.

    Args:
        db_config_id:  Identifier for the DatabaseConfig row.
        database_name: Human-readable name of the source database.
        raw_tables:    List of table-entry dicts produced by the caller
                       (see `_table_entry_from_raw` below for the shape).
        timestamp:     Extraction timestamp; defaults to UTC now.
    """
    if not raw_tables:
        logger.warning(
            f"[SchemaCache] save skipped for db_config_id={db_config_id}: "
            "no tables to cache"
        )
        return

    ts = timestamp or datetime.now(timezone.utc)
    payload = _build_payload(db_config_id, database_name, raw_tables, ts)
    target  = _cache_path(db_config_id)

    # Atomic write: write into a temp file in the same directory, then rename.
    # os.replace() is atomic on POSIX and best-effort atomic on Windows.
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=target.parent, prefix=f".{db_config_id}_", suffix=".tmp"
    )
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, target)
    except Exception:
        # Clean up temp file on failure so it doesn't litter the directory.
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    table_count = len(payload["tables"])
    logger.info(
        f"[SchemaCache] saved db_config_id={db_config_id} "
        f"tables={table_count} → {target}"
    )


def load_schema_cache(db_config_id: int) -> dict | None:
    """
    Load the JSON cache for a db_config.

    Returns:
        The parsed payload dict on success.
        None if the file does not exist or the JSON is corrupt (a warning
        is logged in the corrupt-JSON case so the operator can re-extract).
    """
    path = _cache_path(db_config_id)
    if not path.exists():
        logger.debug(
            f"[SchemaCache] miss db_config_id={db_config_id} "
            f"(file not found: {path})"
        )
        return None

    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        logger.warning(
            f"[SchemaCache] corrupt JSON for db_config_id={db_config_id}: {exc}. "
            "Re-run extraction to rebuild."
        )
        return None
    except OSError as exc:
        logger.warning(
            f"[SchemaCache] cannot read cache for db_config_id={db_config_id}: {exc}"
        )
        return None

    logger.info(
        f"[SchemaCache] loaded db_config_id={db_config_id} "
        f"tables={len(data.get('tables', {}))} "
        f"last_updated={data.get('last_updated', 'unknown')}"
    )
    return data


def delete_schema_cache(db_config_id: int) -> bool:
    """
    Remove the cache file for a db_config (e.g. when the config is deleted).

    Returns True if the file was deleted, False if it did not exist.
    """
    path = _cache_path(db_config_id)
    if not path.exists():
        return False
    try:
        path.unlink()
        logger.info(f"[SchemaCache] deleted db_config_id={db_config_id}")
        return True
    except OSError as exc:
        logger.warning(
            f"[SchemaCache] could not delete cache for db_config_id={db_config_id}: {exc}"
        )
        return False


# ── Downstream consumers ──────────────────────────────────────────────────────

def build_schema_tables(cache: dict) -> dict[str, set[str]]:
    """
    Convert the JSON payload into the {bare_table_name_lower: {col_names_lower}}
    mapping consumed by supervisor._extract_schema_tables_with_cache() for SQL
    validation.

    The key is the BARE table name (without schema prefix) because sqlglot
    resolves unqualified table references to the bare name:
        "dbo.orders" → "orders"

    All values are lowercased for case-insensitive comparison.
    """
    result: dict[str, set[str]] = {}
    for fq_name, meta in cache.get("tables", {}).items():
        # fq_name is "dbo.orders" — extract bare name
        bare = fq_name.split(".")[-1].lower()
        cols = {c.lower() for c in meta.get("columns", []) if c}
        result[bare] = cols
    return result


def build_schema_context(cache: dict, max_tables: int = 8) -> str:
    """
    Build a prompt-ready schema string from the JSON cache.

    Reproduces the same document format as _build_chroma_document() in
    extraction_service.py so the LLM sees a consistent schema regardless
    of whether the context came from ChromaDB or the JSON fallback.

    Only the first `max_tables` tables are included.  This is a last-resort
    path (ChromaDB unavailable) and is NOT semantically filtered — tables are
    included in the order they were stored (ordinal position from the source DB).

    Format per table:
        Table: dbo.orders
        Columns:
          - order_id: INT [PK]
          - customer_id: INT [FK]
          - total_amount: DECIMAL(18)
    """
    tables = cache.get("tables", {})
    if not tables:
        return "(no schema context available)"

    parts: list[str] = []
    for fq_name, meta in list(tables.items())[:max_tables]:
        lines = [f"Table: {fq_name}", "Columns:"]
        col_types = meta.get("column_types", {})
        pk_set    = set(meta.get("primary_keys", []))
        fk_set    = set(meta.get("foreign_keys", []))

        for col in meta.get("columns", []):
            tags = []
            if col in pk_set:
                tags.append("PK")
            if col in fk_set:
                tags.append("FK")
            type_str = col_types.get(col, "")
            tag_str  = f"  [{', '.join(tags)}]" if tags else ""
            col_line = f"  - {col}: {type_str}{tag_str}" if type_str else f"  - {col}{tag_str}"
            lines.append(col_line)

        parts.append("\n".join(lines))

    return "\n\n".join(parts)


# ── Helper used by extraction_service ────────────────────────────────────────

def table_entry_from_connector(
    schema_name: str,
    table_name: str,
    columns: list,          # list[ColumnInfo] from mssql connector
    format_type_fn: Any,    # extraction_service._format_type callable
) -> _TableEntry:
    """
    Convert connector ColumnInfo objects into the dict shape expected by
    save_schema_cache().  Accepts the `_format_type` function as a parameter
    so this module does not need to import from the connector directly.
    """
    return {
        "schema_name": schema_name,
        "table_name":  table_name,
        "columns": [
            {
                "name":  c.column_name,
                "type":  format_type_fn(c),
                "is_pk": c.is_primary_key,
                "is_fk": c.is_foreign_key,
            }
            for c in sorted(columns, key=lambda c: c.ordinal_position)
        ],
    }

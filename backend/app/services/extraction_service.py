"""
Metadata extraction service — hardened (Phase 4.2).

Flow:
  1. Decrypt credentials from DatabaseConfig.
  2. Connect to the target MSSQL DB via the connector.
  3. Persist structured metadata into PostgreSQL (ExtractedTable / ExtractedColumn).
  4. Build ChromaDB documents from raw connector data and upsert.
  5. Build JSON schema cache (data/schema_cache/{id}.json) for fast retrieval.
  6. Clean up stale records (tables dropped from the source DB since last run).
  7. Return an ExtractionResponse summary.

Key design decisions:
  - ChromaDB documents are built from raw connector ColumnInfo objects, NOT from
    the ORM relationship. bulk_save_objects() bypasses SQLAlchemy's session, so
    orm_table.columns would be stale at document-build time.
  - `columns_json` is stored as ChromaDB metadata so _extract_schema_tables() in
    supervisor.py can reconstruct {table: {cols}} without fragile regex parsing.
  - JSON cache (schema_cache_service) stores ALL tables in a single file, written
    atomically after the loop.  It is read by the Supervisor as the primary source
    for {table: {cols}} (SQL validation) and as a fallback schema context when
    ChromaDB returns no results.
  - search_schemas() never raises — returns [] on empty collection or ChromaDB error.
  - Stale PostgreSQL rows, ChromaDB documents, and JSON cache entries are kept
    consistent: if a table disappears from the source DB, it is removed everywhere.
"""

import json
import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.connectors.mssql import ColumnInfo, SchemaInfo, fetch_schema
from app.core.config import settings
from app.db.models import DatabaseConfig, ExtractedColumn, ExtractedTable
from app.schemas.db import ExtractionResponse
from app.services.cache_service import get_chroma_client
from app.services.db_service import decrypt_db_password
import app.services.schema_cache_service as schema_cache_svc

logger = logging.getLogger("parseqri.extraction")


# ── ChromaDB helpers ──────────────────────────────────────────────────────────

def _get_schema_collection():
    """Return (and lazily create) the ChromaDB schema collection."""
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=settings.CHROMA_DB_SCHEMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )


def _format_type(col: ColumnInfo) -> str:
    """
    Build a readable SQL type string from connector ColumnInfo.

    MSSQL INFORMATION_SCHEMA returns max_length == -1 for varchar(MAX) /
    nvarchar(MAX). We surface this as 'MAX' instead of the raw '-1'.
    """
    type_str = col.data_type
    if col.max_length is not None:
        if col.max_length == -1:
            type_str += "(MAX)"
        elif col.max_length > 0:
            type_str += f"({col.max_length})"
    elif col.numeric_precision is not None and col.numeric_precision > 0:
        type_str += f"({col.numeric_precision})"
    return type_str


def _build_chroma_document(
    schema_name: str,
    table_name: str,
    columns: list[ColumnInfo],
) -> str:
    """
    Build a human-readable schema document for ChromaDB embedding.

    Takes raw connector ColumnInfo objects — NOT the ORM ExtractedColumn —
    to avoid the stale-relationship bug caused by bulk_save_objects().

    Document format (must remain consistent; supervisor._extract_schema_tables
    parses it via regex as a fallback for legacy ChromaDB entries):

        Table: dbo.orders
        Columns:
          - order_id: INT [PK, NOT NULL]
          - customer_id: INT [FK → customers.id, NOT NULL]
          - note: NVARCHAR(MAX)
    """
    lines = [
        f"Table: {schema_name}.{table_name}",
        "Columns:",
    ]
    for col in sorted(columns, key=lambda c: c.ordinal_position):
        tags = []
        if col.is_primary_key:
            tags.append("PK")
        if col.is_foreign_key:
            ref_t = col.referenced_table or "?"
            ref_c = col.referenced_column or "?"
            tags.append(f"FK → {ref_t}.{ref_c}")
        if not col.is_nullable:
            tags.append("NOT NULL")

        type_str = _format_type(col)
        tag_str = f"  [{', '.join(tags)}]" if tags else ""
        lines.append(f"  - {col.column_name}: {type_str}{tag_str}")

    return "\n".join(lines)


# ── PostgreSQL persistence ────────────────────────────────────────────────────

def _upsert_table(
    db: Session,
    db_config_id: int,
    schema_name: str,
    table_name: str,
) -> ExtractedTable:
    """Return existing ExtractedTable row or insert a new one."""
    table = (
        db.query(ExtractedTable)
        .filter(
            ExtractedTable.db_config_id == db_config_id,
            ExtractedTable.schema_name == schema_name,
            ExtractedTable.table_name == table_name,
        )
        .first()
    )
    if table is None:
        table = ExtractedTable(
            db_config_id=db_config_id,
            schema_name=schema_name,
            table_name=table_name,
        )
        db.add(table)
        db.flush()  # assign id before child inserts
    return table


def _replace_columns(
    db: Session,
    table: ExtractedTable,
    raw_columns: list[ColumnInfo],
) -> int:
    """
    Delete existing columns for a table and bulk-insert fresh ones.

    Uses bulk_save_objects() for performance. The caller must NOT rely on the
    ORM relationship (table.columns) being up to date after this call — use
    raw_columns directly for any subsequent logic.

    Returns the number of columns inserted.
    """
    db.query(ExtractedColumn).filter(
        ExtractedColumn.table_id == table.id
    ).delete(synchronize_session="fetch")

    new_cols = [
        ExtractedColumn(
            table_id=table.id,
            column_name=c.column_name,
            data_type=c.data_type,
            is_nullable=c.is_nullable,
            is_primary_key=c.is_primary_key,
            is_foreign_key=c.is_foreign_key,
            referenced_table=c.referenced_table,
            referenced_column=c.referenced_column,
            max_length=c.max_length,
            numeric_precision=c.numeric_precision,
            column_default=c.column_default,
            ordinal_position=c.ordinal_position,
        )
        for c in raw_columns
    ]
    db.bulk_save_objects(new_cols)
    return len(new_cols)


def _remove_stale_pg_tables(
    db: Session,
    db_config_id: int,
    current_keys: set[tuple[str, str]],
) -> int:
    """
    Delete ExtractedTable rows (and their columns via DB CASCADE) for tables
    that no longer exist in the source database.

    Uses a bulk DELETE query so the DB-level ondelete="CASCADE" on
    ExtractedColumn.table_id handles child rows without loading them.

    Returns the number of tables deleted.
    """
    existing = (
        db.query(ExtractedTable)
        .filter(ExtractedTable.db_config_id == db_config_id)
        .all()
    )
    stale = [t for t in existing if (t.schema_name, t.table_name) not in current_keys]
    if not stale:
        return 0

    stale_ids = [t.id for t in stale]
    db.query(ExtractedTable).filter(
        ExtractedTable.id.in_(stale_ids)
    ).delete(synchronize_session=False)
    return len(stale_ids)


def _remove_stale_chroma_docs(
    collection,
    db_config_id: int,
    current_keys: set[tuple[str, str]],
) -> int:
    """
    Delete ChromaDB documents for tables that are no longer in the source DB.

    Safe to call even when the collection is empty.
    Returns the number of documents deleted.
    """
    if collection.count() == 0:
        return 0

    try:
        existing = collection.get(
            where={"db_config_id": str(db_config_id)},
            include=["metadatas"],
        )
    except Exception as exc:
        logger.warning(
            f"[Extraction] could not query ChromaDB for stale docs "
            f"(db_config_id={db_config_id}): {exc}"
        )
        return 0

    stale_ids = [
        doc_id
        for doc_id, meta in zip(existing["ids"], existing["metadatas"])
        if (meta.get("schema_name", ""), meta.get("table_name", ""))
        not in current_keys
    ]
    if stale_ids:
        collection.delete(ids=stale_ids)
    return len(stale_ids)


# ── Main extraction entry point ───────────────────────────────────────────────

def extract_and_store(db: Session, config: DatabaseConfig) -> ExtractionResponse:
    """
    Extract schema from the target MSSQL database, persist to PostgreSQL,
    and index into ChromaDB.

    Idempotent — safe to call multiple times:
      • Existing PostgreSQL rows are updated (columns replaced).
      • ChromaDB documents are upserted by stable doc_id.
      • Tables no longer in the source DB are removed from both stores.
    """
    logger.info(
        f"[Extraction] start db_config_id={config.id} "
        f"db={config.database!r} host={config.host}"
    )

    password = decrypt_db_password(config)

    if config.db_type == "mssql":
        schema_info: SchemaInfo = fetch_schema(
            host=config.host,
            port=config.port,
            database=config.database,
            username=config.username,
            password=password,
            driver=config.driver,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Extraction not supported for db_type='{config.db_type}' yet.",
        )

    # ── Step 0: Filter out system tables ──────────────────────────────────────
    filtered_tables = []
    skipped_system = 0
    excluded_schemas = {s.lower() for s in settings.EXCLUDED_SCHEMAS}
    excluded_tables = {t.lower() for t in settings.EXCLUDED_TABLES}

    for t in schema_info.tables:
        if t.schema_name.lower() in excluded_schemas or t.table_name.lower() in excluded_tables:
            logger.debug(f"[Extraction] skipped system table '{t.schema_name}.{t.table_name}'")
            skipped_system += 1
        else:
            filtered_tables.append(t)

    schema_info.tables = filtered_tables

    logger.info(
        f"[Extraction] connector returned {len(schema_info.tables)} business tables "
        f"({skipped_system} system tables skipped) for db_config_id={config.id}"
    )

    collection = _get_schema_collection()
    current_keys: set[tuple[str, str]] = {
        (t.schema_name, t.table_name) for t in schema_info.tables
    }

    # ── Step 1: Remove stale records ──────────────────────────────────────────
    pg_removed = _remove_stale_pg_tables(db, config.id, current_keys)
    if pg_removed:
        logger.info(
            f"[Extraction] removed {pg_removed} stale PostgreSQL table records"
        )

    chroma_removed = _remove_stale_chroma_docs(collection, config.id, current_keys)
    if chroma_removed:
        logger.info(
            f"[Extraction] removed {chroma_removed} stale ChromaDB documents"
        )

    # ── Step 2: Upsert each table ─────────────────────────────────────────────
    tables_stored = 0
    columns_stored = 0
    indexed = 0
    skipped_empty = 0
    # Accumulate entries for the JSON cache (built from raw connector data
    # so it is always consistent with ChromaDB documents).
    cache_entries: list[dict] = []

    for raw_table in schema_info.tables:
        schema_name = raw_table.schema_name
        table_name = raw_table.table_name
        raw_cols = raw_table.columns

        # Tables with 0 columns: persist the row but skip ChromaDB indexing
        # and JSON cache (an empty table has no useful schema information).
        if not raw_cols:
            logger.warning(
                f"[Extraction] '{schema_name}.{table_name}' has 0 columns — "
                "skipping ChromaDB index and JSON cache"
            )
            _upsert_table(db, config.id, schema_name, table_name)
            tables_stored += 1
            skipped_empty += 1
            continue

        # PostgreSQL upsert
        orm_table = _upsert_table(db, config.id, schema_name, table_name)
        col_count = _replace_columns(db, orm_table, raw_cols)
        tables_stored += 1
        columns_stored += col_count

        logger.debug(
            f"[Extraction] stored '{schema_name}.{table_name}' "
            f"({col_count} columns)"
        )

        # ChromaDB upsert — built from raw connector data, NOT orm_table.columns,
        # because bulk_save_objects() leaves the ORM relationship stale.
        doc_id = f"cfg{config.id}_{schema_name}_{table_name}"
        document = _build_chroma_document(schema_name, table_name, raw_cols)

        # Store column names as structured JSON so supervisor._extract_schema_tables
        # can reconstruct {table: {cols}} without regex parsing.
        columns_json = json.dumps([c.column_name for c in raw_cols])

        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[{
                "user_id":      str(config.user_id),
                "db_config_id": str(config.id),
                "schema_name":  schema_name,
                "table_name":   table_name,
                "columns_json": columns_json,
            }],
        )
        indexed += 1

        # Accumulate JSON cache entry using the same raw data.
        # _format_type is passed as a callable so schema_cache_service does not
        # need to import from the connector.
        cache_entries.append(
            schema_cache_svc.table_entry_from_connector(
                schema_name=schema_name,
                table_name=table_name,
                columns=raw_cols,
                format_type_fn=_format_type,
            )
        )

    # ── Step 3: Commit and timestamp ──────────────────────────────────────────
    config.last_extracted_at = datetime.now(timezone.utc)
    db.commit()

    # ── Step 4: Write JSON schema cache (after commit — data is durable) ──────
    try:
        schema_cache_svc.save_schema_cache(
            db_config_id=config.id,
            database_name=config.database,
            raw_tables=cache_entries,
            timestamp=config.last_extracted_at,
        )
    except Exception as exc:
        # Cache write failure must not roll back the extraction or raise to the
        # caller — PostgreSQL and ChromaDB are the authoritative stores.
        logger.error(
            f"[Extraction] JSON cache write failed for db_config_id={config.id}: {exc}. "
            "Extraction is still complete; re-run to rebuild the cache."
        )

    logger.info(
        f"[Extraction] complete db_config_id={config.id} | "
        f"tables_found={len(schema_info.tables)} "
        f"tables_stored={tables_stored} "
        f"columns_stored={columns_stored} "
        f"chroma_indexed={indexed} "
        f"skipped_empty={skipped_empty} "
        f"pg_removed={pg_removed} "
        f"chroma_removed={chroma_removed}"
    )

    return ExtractionResponse(
        db_config_id=config.id,
        tables_found=len(schema_info.tables),
        tables_stored=tables_stored,
        columns_stored=columns_stored,
        indexed_in_chromadb=indexed,
        skipped_empty_tables=skipped_empty,
        skipped_system_tables=skipped_system,
        extracted_at=config.last_extracted_at,
    )


# ── Schema search ─────────────────────────────────────────────────────────────

def search_schemas(
    user_id: int,
    query: str,
    db_config_id: int | None = None,
    n_results: int = 10,
) -> list[dict]:
    """
    Semantic similarity search over extracted schema documents in ChromaDB.

    Returns an empty list (never raises) when:
      - The collection has no documents yet.
      - n_results exceeds the collection size (clamped automatically).
      - ChromaDB raises any internal error.

    Each result dict contains:
      table, schema_name, document, distance, columns_json
    columns_json is the JSON-encoded list of column names stored at index time.
    It is None for legacy entries indexed before Phase 4.1.
    """
    collection = _get_schema_collection()

    total = collection.count()
    if total == 0:
        logger.warning(
            f"[Search] ChromaDB collection '{settings.CHROMA_DB_SCHEMA_COLLECTION}' "
            "is empty — run POST /db/configs/{id}/extract first"
        )
        return []

    # Clamp to actual collection size to prevent ChromaDB from raising when
    # n_results > document count. Note: this is the total, not the filtered count.
    actual_n = min(n_results, total)

    # ChromaDB 0.5.x requires $and when filtering on multiple keys.
    conditions: list[dict] = [{"user_id": str(user_id)}]
    if db_config_id is not None:
        conditions.append({"db_config_id": str(db_config_id)})
    where: dict = conditions[0] if len(conditions) == 1 else {"$and": conditions}

    try:
        results = collection.query(
            query_texts=[query],
            n_results=actual_n,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as exc:
        logger.error(
            f"[Search] ChromaDB query failed "
            f"(user={user_id} config={db_config_id}): {exc}"
        )
        return []

    output: list[dict] = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        output.append({
            "table":        meta.get("table_name", ""),
            "schema_name":  meta.get("schema_name", ""),
            "document":     doc,
            "distance":     round(dist, 4),
            "columns_json": meta.get("columns_json"),  # None for legacy entries
        })

    logger.debug(
        f"[Search] user={user_id} config={db_config_id} "
        f"query={query!r:.50} → {len(output)} results"
    )
    return output

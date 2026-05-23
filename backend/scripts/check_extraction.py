"""
Schema extraction debug helper.

Usage (from d:/ParseQRi/app/backend/):

    # Show extraction summary for a DB config
    python -m scripts.check_extraction summary --config-id 1

    # Run extraction against a live DB config and print results
    python -m scripts.check_extraction extract --config-id 1

    # Show ChromaDB index state for a DB config
    python -m scripts.check_extraction chroma --config-id 1

    # Search ChromaDB (same path as the agent)
    python -m scripts.check_extraction search --config-id 1 --query "customer orders"

Requires the backend .env to be present so settings load correctly.
"""

import argparse
import json
import sys
import os

# Ensure the backend package is importable when run via python -m
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.core.config import settings  # noqa: E402 — must be after sys.path patch
from app.db.database import engine  # noqa: E402
from app.db import models  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_config(db: Session, config_id: int):
    from app.db.models import DatabaseConfig
    cfg = db.query(DatabaseConfig).filter(DatabaseConfig.id == config_id).first()
    if cfg is None:
        print(f"[ERROR] DatabaseConfig id={config_id} not found.")
        sys.exit(1)
    return cfg


def _section(title: str) -> None:
    width = 60
    print("\n" + "─" * width)
    print(f"  {title}")
    print("─" * width)


# ── Commands ──────────────────────────────────────────────────────────────────

def cmd_summary(config_id: int) -> None:
    """Print PostgreSQL extraction summary for a DB config."""
    from app.db.models import ExtractedTable, ExtractedColumn

    with Session(engine) as db:
        cfg = _get_config(db, config_id)
        _section(f"DB Config  id={cfg.id}  name={cfg.name!r}  db={cfg.database!r}")
        print(f"  host         : {cfg.host}:{cfg.port}")
        print(f"  db_type      : {cfg.db_type}")
        print(f"  last_extracted: {cfg.last_extracted_at or '(never)'}")

        tables = (
            db.query(ExtractedTable)
            .filter(ExtractedTable.db_config_id == config_id)
            .order_by(ExtractedTable.schema_name, ExtractedTable.table_name)
            .all()
        )
        _section(f"Extracted tables ({len(tables)} total)")
        if not tables:
            print("  (none — run extraction first)")
            return

        total_cols = 0
        for t in tables:
            col_count = (
                db.query(ExtractedColumn)
                .filter(ExtractedColumn.table_id == t.id)
                .count()
            )
            total_cols += col_count
            pk_cols = (
                db.query(ExtractedColumn)
                .filter(
                    ExtractedColumn.table_id == t.id,
                    ExtractedColumn.is_primary_key.is_(True),
                )
                .count()
            )
            fk_cols = (
                db.query(ExtractedColumn)
                .filter(
                    ExtractedColumn.table_id == t.id,
                    ExtractedColumn.is_foreign_key.is_(True),
                )
                .count()
            )
            flag = " [EMPTY]" if col_count == 0 else ""
            print(
                f"  {t.schema_name}.{t.table_name:<40} "
                f"cols={col_count:<4} pk={pk_cols} fk={fk_cols}{flag}"
            )

        print(f"\n  Total columns : {total_cols}")


def cmd_extract(config_id: int) -> None:
    """Run extraction for a DB config and print the result."""
    from app.services.extraction_service import extract_and_store

    _section(f"Running extraction for db_config_id={config_id}")
    with Session(engine) as db:
        cfg = _get_config(db, config_id)
        try:
            result = extract_and_store(db, cfg)
        except Exception as exc:
            print(f"[ERROR] Extraction failed: {exc}")
            sys.exit(1)

    print(f"  tables_found         : {result.tables_found}")
    print(f"  tables_stored        : {result.tables_stored}")
    print(f"  columns_stored       : {result.columns_stored}")
    print(f"  indexed_in_chromadb  : {result.indexed_in_chromadb}")
    print(f"  skipped_empty_tables : {result.skipped_empty_tables}")
    print(f"  extracted_at         : {result.extracted_at}")
    print("\n[OK] Extraction complete. Run 'summary' to inspect results.")


def cmd_chroma(config_id: int) -> None:
    """Print ChromaDB index state for a DB config."""
    from app.services.cache_service import get_chroma_client

    _section(f"ChromaDB index — db_config_id={config_id}")
    client = get_chroma_client()
    try:
        col = client.get_or_create_collection(
            name=settings.CHROMA_DB_SCHEMA_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        print(f"[ERROR] Cannot connect to ChromaDB: {exc}")
        sys.exit(1)

    total = col.count()
    print(f"  Collection name  : {settings.CHROMA_DB_SCHEMA_COLLECTION}")
    print(f"  Total documents  : {total}")

    if total == 0:
        print("  (empty — run extraction first)")
        return

    try:
        docs = col.get(
            where={"db_config_id": str(config_id)},
            include=["metadatas", "documents"],
        )
    except Exception as exc:
        print(f"[ERROR] ChromaDB get failed: {exc}")
        sys.exit(1)

    ids = docs["ids"]
    metas = docs["metadatas"]
    documents = docs["documents"]

    print(f"  Docs for config  : {len(ids)}")
    print()

    for doc_id, meta, doc_text in zip(ids, metas, documents):
        cols_raw = meta.get("columns_json")
        col_names: list[str] = json.loads(cols_raw) if cols_raw else []
        print(f"  [{doc_id}]")
        print(f"    table      : {meta.get('schema_name')}.{meta.get('table_name')}")
        print(f"    columns    : {len(col_names)}")
        if col_names:
            preview = ", ".join(col_names[:6])
            suffix = f", +{len(col_names) - 6} more" if len(col_names) > 6 else ""
            print(f"    col names  : {preview}{suffix}")
        print(f"    doc lines  : {len(doc_text.splitlines())}")
        print()


def cmd_search(config_id: int, query: str, n_results: int = 5) -> None:
    """Run semantic search and print results (same path as SchemaFilteringAgent)."""
    from app.services.extraction_service import search_schemas

    _section(f"Schema search — config={config_id} n={n_results}")
    print(f"  Query: {query!r}\n")

    results = search_schemas(
        user_id=0,           # not filtered by user_id in this debug script
        query=query,
        db_config_id=config_id,
        n_results=n_results,
    )

    if not results:
        print("  (no results)")
        return

    for i, r in enumerate(results, 1):
        cols_raw = r.get("columns_json")
        col_names: list[str] = json.loads(cols_raw) if cols_raw else []
        print(f"  [{i}] {r['schema_name']}.{r['table']}  distance={r['distance']}")
        if col_names:
            preview = ", ".join(col_names[:8])
            suffix = f", +{len(col_names) - 8} more" if len(col_names) > 8 else ""
            print(f"       columns: {preview}{suffix}")
        print()


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="ParseQRi schema extraction debug tool"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd in ("summary", "extract", "chroma"):
        p = sub.add_parser(cmd)
        p.add_argument("--config-id", type=int, required=True)

    p_search = sub.add_parser("search")
    p_search.add_argument("--config-id", type=int, required=True)
    p_search.add_argument("--query", type=str, required=True)
    p_search.add_argument("--n", type=int, default=5)

    args = parser.parse_args()

    # Ensure DB tables exist (non-destructive)
    models.Base.metadata.create_all(bind=engine)

    if args.command == "summary":
        cmd_summary(args.config_id)
    elif args.command == "extract":
        cmd_extract(args.config_id)
    elif args.command == "chroma":
        cmd_chroma(args.config_id)
    elif args.command == "search":
        cmd_search(args.config_id, args.query, args.n)


if __name__ == "__main__":
    main()

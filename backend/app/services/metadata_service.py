from sqlalchemy.orm import Session

from app.db.models import SchemaMetadata
from app.services.cache_service import get_or_create_collection


def store_schema_metadata(
    db: Session,
    tenant_id: str,
    table_name: str,
    column_definitions: str,
    description: str = "",
) -> SchemaMetadata:
    """Persist schema metadata to PostgreSQL and index into ChromaDB."""
    record = SchemaMetadata(
        tenant_id=tenant_id,
        table_name=table_name,
        column_definitions=column_definitions,
        description=description,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    _index_schema_in_chroma(tenant_id, table_name, column_definitions, record.id)
    return record


def _index_schema_in_chroma(
    tenant_id: str,
    table_name: str,
    column_definitions: str,
    record_id: int,
) -> None:
    """Embed and store schema context in ChromaDB for semantic retrieval."""
    collection = get_or_create_collection()
    doc_id = f"{tenant_id}_{table_name}_{record_id}"

    collection.upsert(
        ids=[doc_id],
        documents=[column_definitions],
        metadatas=[{"tenant_id": tenant_id, "table_name": table_name}],
    )


def search_schema_context(tenant_id: str, query: str, n_results: int = 5) -> list[dict]:
    """Semantic search over schema metadata for a given tenant."""
    collection = get_or_create_collection()
    results = collection.query(
        query_texts=[query],
        n_results=n_results,
        where={"tenant_id": tenant_id},
    )

    output = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        output.append({"table": meta.get("table_name"), "schema": doc})
    return output

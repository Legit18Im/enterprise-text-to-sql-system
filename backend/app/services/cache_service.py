import logging
import os
from typing import Optional

# Must be set before importing chromadb to suppress telemetry noise (0.5.x)
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_ANONYMIZED_TELEMETRY", "False")

import chromadb

from app.core.config import settings

logger = logging.getLogger("parseqri.chroma")

_chroma_client: Optional[chromadb.ClientAPI] = None


def get_chroma_client() -> chromadb.ClientAPI:
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)
        logger.info("[ChromaDB] PersistentClient created at %s", settings.CHROMA_PERSIST_DIRECTORY)
    return _chroma_client


def get_or_create_collection() -> chromadb.Collection:
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=settings.CHROMA_DB_SCHEMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )


def init_chroma() -> None:
    """
    Called at application startup.
    Creates the collection and seeds a dummy document for smoke-testing.
    Failure is non-fatal — logged and swallowed so the server still starts.
    """
    client = get_chroma_client()
    logger.info("[ChromaDB] Path: %s | Total collections: %d", settings.CHROMA_PERSIST_DIRECTORY, len(client.list_collections()))
    
    collection = get_or_create_collection()
    logger.info(
        "[ChromaDB] Collection '%s' ready | Document count: %d", 
        settings.CHROMA_DB_SCHEMA_COLLECTION, 
        collection.count()
    )

    try:
        existing = collection.get(ids=["seed_doc"])
        if not existing["ids"]:
            collection.add(
                ids=["seed_doc"],
                documents=["ParseQRi schema_metadata collection initialised."],
                metadatas=[{"tenant_id": "system", "table_name": "__seed__"}],
            )
            logger.info("[ChromaDB] Seed document added")
    except Exception as exc:
        # Embedding model download may fail on first run — not startup-critical.
        logger.warning("[ChromaDB] Seed document skipped: %s", exc)

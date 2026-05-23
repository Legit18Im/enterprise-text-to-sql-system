"""
SchemaFilteringAgent — retrieve the most relevant schema tables for a query.

Delegates entirely to search_schemas() in extraction_service.py.
"""

import time
from dataclasses import dataclass

from app.agents.base import BaseAgent
from app.services.extraction_service import search_schemas

MAX_SCHEMA_TABLES = 3


@dataclass
class SchemaFilterResult:
    schema_context: str       # formatted text injected into the LLM prompt
    tables_found: list[dict]  # raw ChromaDB results (table, schema_name, document, distance, columns_json)
    table_count: int


class SchemaFilteringAgent(BaseAgent):
    """
    Query ChromaDB for schema tables most semantically relevant to the user's
    natural language question and return them as a formatted context block.
    """

    @property
    def name(self) -> str:
        return "SchemaFilteringAgent"

    def run(
        self,
        user_id: int,
        natural_query: str,
        db_config_id: int,
        n_results: int = MAX_SCHEMA_TABLES,
    ) -> SchemaFilterResult:
        self.log_start(
            f"user={user_id} config={db_config_id} n_results={n_results}"
        )

        chroma_start = time.monotonic()
        results = search_schemas(
            user_id=user_id,
            query=natural_query,
            db_config_id=db_config_id,
            n_results=n_results,
        )
        chroma_ms = int((time.monotonic() - chroma_start) * 1000)
        self.logger.info(f"[{self.name}] TIMING: Chroma query took {chroma_ms}ms")

        if results:
            distances = [r["distance"] for r in results]
            self.logger.debug(
                f"[{self.name}] distances: "
                f"min={min(distances):.4f} max={max(distances):.4f} "
                f"tables={[r['table'] for r in results]}"
            )
            self.logger.debug(f"[DEBUG] retrieved docs: {[r['document'] for r in results]}")
            self.logger.debug(f"[DEBUG] similarity scores: {distances}")
            self.logger.debug(f"[DEBUG] selected tables: {[r['table'] for r in results]}")
        else:
            self.logger.warning(
                f"[{self.name}] no schema tables found for "
                f"user={user_id} config={db_config_id} — "
                "has extraction been run?"
            )

        schema_context = _build_schema_context(results)

        result = SchemaFilterResult(
            schema_context=schema_context,
            tables_found=results,
            table_count=len(results),
        )
        self.log_done(f"tables_found={len(results)}")
        return result


def _build_schema_context(schema_results: list[dict]) -> str:
    """
    Flatten ChromaDB search results into a prompt-ready schema string.
    Results are already ordered by relevance (smallest cosine distance first).
    """
    if not schema_results:
        return "(no schema context available)"
    return "\n\n".join(r["document"] for r in schema_results[:MAX_SCHEMA_TABLES])

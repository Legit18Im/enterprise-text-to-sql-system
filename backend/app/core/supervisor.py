"""
Supervisor — orchestrates the Text-to-SQL multi-agent pipeline.

Agent execution order:
  1. IntentAgent          — classify query intent + confidence gate
  2. SchemaFilteringAgent — retrieve relevant schema from ChromaDB
  3. SQLGenerationAgent   — generate SQL via Ollama  (retried up to MAX_ATTEMPTS)
  4. SQLValidationAgent   — validate SQL with sqlglot (per generation attempt)
  5. [Supervisor]         — execute validated SQL against target DB
  6. ResponseFormattingAgent — shape results into a clean response object

The Supervisor owns execution routing (not an agent) because execution is
a side effect, not a reasoning step.

External contract:
    result = Supervisor().run(context)   →  PipelineResult

query_pipeline.run_query() calls this and maps PipelineResult → QueryResponse.
The route layer (routes/query.py) is untouched.
"""

import json
import logging
import re
import time
from dataclasses import dataclass, field

from fastapi import HTTPException, status

from app.db.models import DatabaseConfig
from app.agents.intent_agent import IntentAgent, IntentResult
from app.agents.schema_agent import SchemaFilteringAgent, SchemaFilterResult
from app.agents.sql_generation_agent import SQLGenerationAgent, SQLGenerationResult
from app.agents.sql_validation_agent import SQLValidationAgent
from app.agents.response_agent import ResponseFormattingAgent, FormattedResponse
from app.services.sql_service import ValidationResult
from app.llm.ollama_client import OllamaError
from app.connectors.mssql import execute_query as mssql_execute
import app.services.query_cache_service as cache_svc
import app.services.schema_cache_service as schema_cache_svc

logger = logging.getLogger("parseqri.supervisor")

# Maximum SQL generation + validation cycles before giving up
MAX_ATTEMPTS = 3


# ── Data contracts ────────────────────────────────────────────────────────────

@dataclass
class SupervisorContext:
    """Everything the Supervisor needs to run the full pipeline."""
    user_id: int
    natural_query: str
    db_config: DatabaseConfig
    db_password: str
    max_rows: int

    @property
    def db_type(self) -> str:
        return self.db_config.db_type


@dataclass
class PipelineResult:
    """
    Unified result returned by the Supervisor.
    query_pipeline.py maps this to a QueryResponse.
    """
    # Core outputs
    generated_sql: str
    schema_context_used: str
    data: list[dict]
    row_count: int
    status: str          # success | validation_failed | execution_error | llm_error | clarification_needed

    # Error / clarification
    error: str | None
    clarification_message: str | None

    # Agent metadata
    intent_type: str
    intent_confidence: int
    attempts_used: int

    # Response formatting
    column_names: list[str] = field(default_factory=list)
    truncated: bool = False
    summary: str = ""

    # Phase 4
    from_cache: bool = False


# ── Agent singletons (stateless — safe to share) ──────────────────────────────

_intent_agent     = IntentAgent()
_schema_agent     = SchemaFilteringAgent()
_generation_agent = SQLGenerationAgent()
_validation_agent = SQLValidationAgent()
_response_agent   = ResponseFormattingAgent()


# ── Supervisor ────────────────────────────────────────────────────────────────

class Supervisor:
    """
    Orchestrate agents to produce a PipelineResult from a SupervisorContext.

    Retry logic:
        If SQLValidationAgent rejects the generated SQL, the Supervisor
        feeds the failed SQL and validation error back to SQLGenerationAgent
        and retries — up to MAX_ATTEMPTS times total.

    Clarification gate:
        If IntentAgent confidence < CLARIFICATION_THRESHOLD (70), the
        Supervisor returns immediately with status="clarification_needed"
        instead of calling the LLM.

    Hard failures (HTTP exceptions):
        - db_config not found / not owned (raised by get_db_config upstream)
        - No schema metadata found for this config (raises HTTP 422 here)

    Soft failures (returned as PipelineResult with non-success status):
        - llm_error       — Ollama unreachable or timed out
        - validation_failed — all MAX_ATTEMPTS exhausted without valid SQL
        - execution_error — valid SQL that the target DB rejects
    """

    def run(self, ctx: SupervisorContext) -> PipelineResult:
        wall_start = time.monotonic()
        logger.info(
            f"[Supervisor] start user={ctx.user_id} "
            f"config={ctx.db_config.id} query={ctx.natural_query!r:.60}"
        )

        # ── Cache check (before any agents) ──────────────────────────────────
        scope = cache_svc.make_scope_key(ctx.user_id, ctx.db_config.id, "db")
        hit = cache_svc.lookup(scope, ctx.natural_query)
        if hit:
            entry = hit.entry
            logger.info(
                f"[Supervisor] cache {hit.match_type} hit "
                f"similarity={hit.similarity:.1f}"
            )
            return PipelineResult(
                generated_sql=entry.generated_sql,
                schema_context_used="",
                data=entry.data,
                row_count=entry.row_count,
                status="success",
                error=None,
                clarification_message=None,
                intent_type=entry.intent_type,
                intent_confidence=entry.intent_confidence,
                attempts_used=entry.attempts_used,
                column_names=entry.column_names,
                truncated=entry.truncated,
                summary=entry.summary,
                from_cache=True,
            )

        # ── Agent 1: Intent ───────────────────────────────────────────────────
        intent: IntentResult = _intent_agent.run(ctx.natural_query)

        if intent.clarification_needed:
            logger.info(
                f"[Supervisor] clarification_needed "
                f"intent={intent.intent_type} confidence={intent.confidence}"
            )
            return PipelineResult(
                generated_sql="",
                schema_context_used="",
                data=[],
                row_count=0,
                status="clarification_needed",
                error=None,
                clarification_message=intent.clarification_message,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=0,
            )

        # ── Agent 2: Schema retrieval ─────────────────────────────────────────
        schema: SchemaFilterResult = _schema_agent.run(
            user_id=ctx.user_id,
            natural_query=ctx.natural_query,
            db_config_id=ctx.db_config.id,
        )

        if schema.table_count == 0:
            # ChromaDB returned nothing — try the JSON schema cache as a
            # last-resort context (covers offline / cold-start scenarios).
            schema = _schema_from_cache_fallback(ctx.db_config.id, schema)
            if schema.table_count == 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"No schema metadata found for db_config_id={ctx.db_config.id}. "
                        "Run POST /db/configs/{id}/extract first."
                    ),
                )

        # Build {table: {cols}} for SQL validation.
        # Priority: JSON cache (exact, all tables) → ChromaDB metadata parsing.
        schema_tables = _extract_schema_tables_with_cache(
            ctx.db_config.id, schema.tables_found
        )

        # ── Agents 3 + 4: Generation → Validation (with retry) ───────────────
        last_validation: ValidationResult | None = None
        last_raw_sql = ""
        attempts_used = 0

        for attempt in range(1, MAX_ATTEMPTS + 1):
            attempts_used = attempt

            # Agent 3: Generate SQL
            try:
                gen: SQLGenerationResult = _generation_agent.run(
                    natural_query=ctx.natural_query,
                    schema_context=schema.schema_context,
                    db_type=ctx.db_type,
                    attempt=attempt,
                    failed_sql=last_raw_sql if attempt > 1 else None,
                    validation_error=last_validation.error if (last_validation and attempt > 1) else None,
                )
            except OllamaError as exc:
                logger.error(f"[Supervisor] llm_error attempt={attempt}: {exc}")
                return PipelineResult(
                    generated_sql=last_raw_sql,
                    schema_context_used=schema.schema_context,
                    data=[],
                    row_count=0,
                    status="llm_error",
                    error=str(exc),
                    clarification_message=None,
                    intent_type=intent.intent_type,
                    intent_confidence=intent.confidence,
                    attempts_used=attempts_used,
                )

            last_raw_sql = gen.raw_sql

            # Agent 4: Validate SQL (with schema-level checks)
            last_validation = _validation_agent.run(
                raw_sql=gen.raw_sql,
                db_type=ctx.db_type,
                schema_tables=schema_tables,
            )

            if last_validation.is_valid:
                logger.info(
                    f"[Supervisor] validation passed on attempt={attempt}"
                )
                break

            logger.warning(
                f"[Supervisor] validation failed attempt={attempt}/{MAX_ATTEMPTS}: "
                f"{last_validation.error}"
            )
            # Loop continues — next iteration feeds the error back to the LLM

        else:
            # Exhausted all attempts without a valid SQL
            logger.error(
                f"[Supervisor] validation_failed after {MAX_ATTEMPTS} attempts"
            )
            return PipelineResult(
                generated_sql=last_validation.sql if last_validation else last_raw_sql,
                schema_context_used=schema.schema_context,
                data=[],
                row_count=0,
                status="validation_failed",
                error=(
                    f"SQL generation failed after {MAX_ATTEMPTS} attempts. "
                    f"Last error: {last_validation.error if last_validation else 'unknown'}"
                ),
                clarification_message=None,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=attempts_used,
            )

        validated_sql = last_validation.sql

        # ── Security Validation ───────────────────────────────────────────────
        from app.utils.sql_security import is_safe_sql
        if not is_safe_sql(validated_sql):
            logger.warning(f"[Supervisor] Blocked unsafe SQL execution: {validated_sql}")
            return PipelineResult(
                generated_sql=validated_sql,
                schema_context_used=schema.schema_context,
                data=[],
                row_count=0,
                status="blocked",
                error="Unsafe SQL operation detected",
                clarification_message=None,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=attempts_used,
            )

        # ── Execute SQL ───────────────────────────────────────────────────────
        db_exec_start = time.monotonic()
        try:
            data, row_count = self._execute(ctx, validated_sql)
            db_exec_ms = int((time.monotonic() - db_exec_start) * 1000)
            logger.info(f"[Supervisor] TIMING: DB execution took {db_exec_ms}ms")
        except Exception as exc:
            logger.error(f"[Supervisor] execution_error: {exc}")
            return PipelineResult(
                generated_sql=validated_sql,
                schema_context_used=schema.schema_context,
                data=[],
                row_count=0,
                status="execution_error",
                error=str(exc),
                clarification_message=None,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=attempts_used,
            )

        # ── Agent 5: Response formatting ──────────────────────────────────────
        formatted: FormattedResponse = _response_agent.run(
            data=data,
            max_rows=ctx.max_rows,
            generated_sql=validated_sql,
            intent_type=intent.intent_type,
        )

        # ── Cache store ───────────────────────────────────────────────────────
        cache_svc.store(scope, ctx.natural_query, {
            "generated_sql":     validated_sql,
            "data":              formatted.data,
            "row_count":         formatted.row_count,
            "column_names":      formatted.column_names,
            "truncated":         formatted.truncated,
            "summary":           formatted.summary,
            "intent_type":       intent.intent_type,
            "intent_confidence": intent.confidence,
            "attempts_used":     attempts_used,
        })

        elapsed_ms = int((time.monotonic() - wall_start) * 1000)
        logger.info(
            f"[Supervisor] success rows={row_count} "
            f"attempts={attempts_used} elapsed_ms={elapsed_ms}"
        )

        return PipelineResult(
            generated_sql=validated_sql,
            schema_context_used=schema.schema_context,
            data=formatted.data,
            row_count=formatted.row_count,
            status="success",
            error=None,
            clarification_message=None,
            intent_type=intent.intent_type,
            intent_confidence=intent.confidence,
            attempts_used=attempts_used,
            column_names=formatted.column_names,
            truncated=formatted.truncated,
            summary=formatted.summary,
            from_cache=False,
        )

    # ── Private helpers ───────────────────────────────────────────────────────

    def _execute(
        self,
        ctx: SupervisorContext,
        sql: str,
    ) -> tuple[list[dict], int]:
        """Route execution to the appropriate connector."""
        if ctx.db_type == "mssql":
            return mssql_execute(
                host=ctx.db_config.host,
                port=ctx.db_config.port,
                database=ctx.db_config.database,
                username=ctx.db_config.username,
                password=ctx.db_password,
                sql=sql,
                driver=ctx.db_config.driver,
                max_rows=ctx.max_rows,
            )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Query execution not supported for db_type='{ctx.db_type}' yet.",
        )


# ── Module-level helpers ──────────────────────────────────────────────────────

def _schema_from_cache_fallback(
    db_config_id: int,
    empty_schema: "SchemaFilterResult",
) -> "SchemaFilterResult":
    """
    When ChromaDB returns zero results, attempt to build a SchemaFilterResult
    from the JSON schema cache (data/schema_cache/{db_config_id}.json).

    This covers two real-world scenarios:
      - Cold start: ChromaDB index was wiped / not yet warm.
      - Offline extraction: schema was extracted on a different node.

    The fallback context is NOT semantically filtered (no cosine ranking) —
    it includes up to MAX_SCHEMA_TABLES tables in insertion order.  This is
    acceptable as a last resort; the LLM can still generate correct SQL if
    the relevant tables happen to be in the first few.

    Returns the original empty_schema unchanged if no cache file exists.
    """
    from app.agents.schema_agent import MAX_SCHEMA_TABLES

    cache = schema_cache_svc.load_schema_cache(db_config_id)
    if not cache or not cache.get("tables"):
        return empty_schema

    logger.warning(
        f"[Supervisor] ChromaDB returned 0 tables for config={db_config_id}. "
        "Falling back to JSON schema cache."
    )

    # Build schema_context string in the same document format as ChromaDB results
    schema_context = schema_cache_svc.build_schema_context(
        cache, max_tables=MAX_SCHEMA_TABLES
    )

    # Reconstruct a synthetic tables_found list so downstream code
    # (_extract_schema_tables_with_cache) can consume the cache directly.
    # Each synthetic entry mirrors the shape returned by search_schemas().
    import json as _json
    synthetic_tables: list[dict] = []
    for fq_name, meta in list(cache["tables"].items())[:MAX_SCHEMA_TABLES]:
        bare = fq_name.split(".")[-1]
        schema_part = fq_name.split(".")[0] if "." in fq_name else "dbo"
        synthetic_tables.append({
            "table":        bare,
            "schema_name":  schema_part,
            "document":     "",         # not needed; cache path bypasses parsing
            "distance":     0.0,
            "columns_json": _json.dumps(meta.get("columns", [])),
        })

    logger.info(
        f"[Supervisor] JSON cache fallback: "
        f"config={db_config_id} tables={len(synthetic_tables)}"
    )

    return SchemaFilterResult(
        schema_context=schema_context,
        tables_found=synthetic_tables,
        table_count=len(synthetic_tables),
    )


def _extract_schema_tables_with_cache(
    db_config_id: int,
    tables_found: list[dict],
) -> dict[str, set[str]]:
    """
    Build {bare_table_name_lower: {col_names_lower}} for SQL validation.

    Priority:
      1. JSON schema cache — load once, get ALL tables with exact column names.
         This is O(1) file read + JSON parse, handles every column-name edge
         case (spaces, hyphens, Unicode) because it was built from raw connector
         ColumnInfo objects, not regex-parsed from document text.
      2. ChromaDB metadata — parse `columns_json` field from search results
         (set by extraction_service Phase 4.1+).
      3. Regex fallback — parse document text for legacy ChromaDB entries.

    The JSON cache path is preferred because it contains the FULL schema (all
    tables), not just the top-N semantically relevant ones returned by ChromaDB.
    This means SQL validation can catch references to ANY table, even one that
    didn't rank in the top results for this particular query.
    """
    cache = schema_cache_svc.load_schema_cache(db_config_id)
    if cache:
        logger.debug(
            f"[Supervisor] schema_tables from JSON cache "
            f"(db_config_id={db_config_id} "
            f"tables={len(cache.get('tables', {}))})"
        )
        return schema_cache_svc.build_schema_tables(cache)

    # Cache miss — fall through to ChromaDB result parsing
    logger.debug(
        f"[Supervisor] schema_tables cache miss db_config_id={db_config_id} "
        "→ parsing ChromaDB results"
    )
    return _extract_schema_tables(tables_found)


def _extract_schema_tables(tables_found: list[dict]) -> dict[str, set[str]]:
    """
    Build {table_name_lower: {col_names_lower}} from ChromaDB search results.

    Two-path strategy:
      1. Fast path  — read the pre-built `columns_json` field stored in ChromaDB
                      metadata by extraction_service (Phase 4.1+). Handles column
                      names with spaces, hyphens, Unicode, or any special chars.
      2. Regex path — parse the document text for legacy ChromaDB entries that
                      were indexed before `columns_json` was added. The regex is
                      made robust: `(.+?)` instead of `\w+` so names with spaces
                      and hyphens are captured correctly.

    Only the bare table name (no schema prefix) is used as the key because
    sqlglot resolves unqualified table references to the bare name.
    """
    # Matches lines like:  "  - My Column Name: INT [NOT NULL]"
    # (.+?) stops at the first ': ' (colon-space), which is always the type
    # separator in _build_chroma_document.  Non-greedy so it won't overshoot.
    _COL_RE = re.compile(r"^\s{1,8}-\s+(.+?):\s", re.MULTILINE)

    result: dict[str, set[str]] = {}

    for entry in tables_found:
        table_name = (entry.get("table") or "").lower()
        if not table_name:
            continue

        # ── Fast path: structured metadata (Phase 4.1+) ───────────────────────
        columns_json = entry.get("columns_json")
        if columns_json:
            try:
                cols = json.loads(columns_json)
                result[table_name] = {c.lower() for c in cols if c}
                continue
            except (json.JSONDecodeError, TypeError):
                pass  # fall through to regex

        # ── Fallback: parse document text (legacy entries) ────────────────────
        doc = entry.get("document", "")
        result[table_name] = {
            m.strip().lower()
            for m in _COL_RE.findall(doc)
            if m.strip()
        }

    return result

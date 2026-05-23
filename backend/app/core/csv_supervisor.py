"""
CsvSupervisor — lightweight pipeline for CSV table queries.

Reuses three agents unchanged (SQLGenerationAgent, SQLValidationAgent,
ResponseFormattingAgent). Skips IntentAgent and SchemaFilteringAgent because:
  - The schema is known exactly from CsvTable metadata (no ChromaDB search).
  - Intent classification isn't needed when the target table is fixed.

The query still goes through:
  1. IntentAgent         — confidence gate (same threshold as main Supervisor)
  2. SQLGenerationAgent  — generate SQL (with retry up to MAX_ATTEMPTS)
  3. SQLValidationAgent  — validate + schema checks (table/column + CSV guard)
  4. PostgreSQL execute  — via connectors/postgresql.py (app's own DB)
  5. ResponseFormattingAgent — format results

CSV security guard: after validation, the Supervisor confirms the generated SQL
references ONLY the intended CSV table. This prevents the LLM from querying
system tables like `users` or `query_history`.

External contract:
    result = CsvSupervisor().run(ctx)   →  PipelineResult
"""

import logging
import re
import time
from dataclasses import dataclass, field



from app.agents.intent_agent import IntentAgent, IntentResult
from app.agents.sql_generation_agent import SQLGenerationAgent, SQLGenerationResult
from app.agents.sql_validation_agent import SQLValidationAgent
from app.agents.response_agent import ResponseFormattingAgent, FormattedResponse
from app.core.supervisor import PipelineResult, MAX_ATTEMPTS   # reuse constants + dataclass
from app.services.sql_service import ValidationResult
from app.llm.ollama_client import OllamaError
from app.connectors.postgresql import execute_csv_query
import app.services.query_cache_service as cache_svc

logger = logging.getLogger("parseqri.csv_supervisor")


# ── Context ───────────────────────────────────────────────────────────────────

@dataclass
class CsvSupervisorContext:
    """Everything CsvSupervisor needs to run the pipeline."""
    user_id: int
    natural_query: str
    csv_table_id: int
    csv_table_name: str          # PostgreSQL table name (e.g., csv_u1_abc123)
    schema_context: str          # pre-built from CsvTable metadata
    schema_tables: dict[str, set[str]]  # {table_name: {col_names}} for validation
    max_rows: int
    db_type: str = "csv"         # treated as "postgresql" dialect


# ── Agent singletons ──────────────────────────────────────────────────────────

_intent_agent     = IntentAgent()
_generation_agent = SQLGenerationAgent()
_validation_agent = SQLValidationAgent()
_response_agent   = ResponseFormattingAgent()


# ── Supervisor ────────────────────────────────────────────────────────────────

class CsvSupervisor:
    """
    Orchestrate CSV Text-to-SQL pipeline.

    Key differences from main Supervisor:
      - Schema is provided in ctx.schema_context (no ChromaDB needed).
      - Execution uses connectors/postgresql.py (app's PostgreSQL).
      - A CSV security guard rejects SQL referencing non-CSV tables.
      - Cache scope is "csv:{user_id}:{csv_table_id}".
    """

    def run(self, ctx: CsvSupervisorContext) -> PipelineResult:
        wall_start = time.monotonic()
        logger.info(
            f"[CsvSupervisor] start user={ctx.user_id} "
            f"table={ctx.csv_table_name} query={ctx.natural_query!r:.60}"
        )

        # ── Cache check ───────────────────────────────────────────────────────
        scope = cache_svc.make_scope_key(ctx.user_id, ctx.csv_table_id, "csv")
        hit = cache_svc.lookup(scope, ctx.natural_query)
        if hit:
            entry = hit.entry
            logger.info(
                f"[CsvSupervisor] cache {hit.match_type} hit "
                f"similarity={hit.similarity:.1f}"
            )
            return PipelineResult(
                generated_sql=entry.generated_sql,
                schema_context_used=ctx.schema_context,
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

        # ── Intent gate ───────────────────────────────────────────────────────
        intent: IntentResult = _intent_agent.run(ctx.natural_query)
        if intent.clarification_needed:
            return PipelineResult(
                generated_sql="",
                schema_context_used=ctx.schema_context,
                data=[],
                row_count=0,
                status="clarification_needed",
                error=None,
                clarification_message=intent.clarification_message,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=0,
            )

        # ── Generation → Validation loop (with retry) ─────────────────────────
        last_validation: ValidationResult | None = None
        last_raw_sql = ""
        attempts_used = 0

        for attempt in range(1, MAX_ATTEMPTS + 1):
            attempts_used = attempt

            try:
                gen: SQLGenerationResult = _generation_agent.run(
                    natural_query=ctx.natural_query,
                    schema_context=ctx.schema_context,
                    db_type=ctx.db_type,
                    attempt=attempt,
                    failed_sql=last_raw_sql if attempt > 1 else None,
                    validation_error=last_validation.error if (last_validation and attempt > 1) else None,
                )
            except OllamaError as exc:
                return PipelineResult(
                    generated_sql=last_raw_sql,
                    schema_context_used=ctx.schema_context,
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

            last_validation = _validation_agent.run(
                raw_sql=gen.raw_sql,
                db_type=ctx.db_type,
                schema_tables=ctx.schema_tables,
            )

            if not last_validation.is_valid:
                logger.warning(
                    f"[CsvSupervisor] validation failed "
                    f"attempt={attempt}/{MAX_ATTEMPTS}: {last_validation.error}"
                )
                continue

            # Security guard: only the intended CSV table is allowed
            guard_err = _csv_table_guard(last_validation.sql, ctx.csv_table_name)
            if guard_err:
                # Treat as a validation failure so the LLM can retry
                last_validation = ValidationResult(
                    is_valid=False,
                    sql=last_validation.sql,
                    error=guard_err,
                )
                logger.warning(
                    f"[CsvSupervisor] CSV guard failed attempt={attempt}: {guard_err}"
                )
                continue

            break   # valid + safe
        else:
            return PipelineResult(
                generated_sql=last_validation.sql if last_validation else last_raw_sql,
                schema_context_used=ctx.schema_context,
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
            logger.warning(f"[CsvSupervisor] Blocked unsafe SQL execution: {validated_sql}")
            return PipelineResult(
                generated_sql=validated_sql,
                schema_context_used=ctx.schema_context,
                data=[],
                row_count=0,
                status="blocked",
                error="Unsafe SQL operation detected",
                clarification_message=None,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=attempts_used,
            )

        # ── Execute against PostgreSQL ─────────────────────────────────────────
        try:
            data, row_count = execute_csv_query(validated_sql, max_rows=ctx.max_rows)
        except Exception as exc:
            logger.error(f"[CsvSupervisor] execution_error: {exc}")
            return PipelineResult(
                generated_sql=validated_sql,
                schema_context_used=ctx.schema_context,
                data=[],
                row_count=0,
                status="execution_error",
                error=str(exc),
                clarification_message=None,
                intent_type=intent.intent_type,
                intent_confidence=intent.confidence,
                attempts_used=attempts_used,
            )

        # ── Response formatting ────────────────────────────────────────────────
        formatted: FormattedResponse = _response_agent.run(
            data=data,
            max_rows=ctx.max_rows,
            generated_sql=validated_sql,
            intent_type=intent.intent_type,
        )

        # ── Cache store ───────────────────────────────────────────────────────
        cache_svc.store(scope, ctx.natural_query, {
            "generated_sql":    validated_sql,
            "data":             formatted.data,
            "row_count":        formatted.row_count,
            "column_names":     formatted.column_names,
            "truncated":        formatted.truncated,
            "summary":          formatted.summary,
            "intent_type":      intent.intent_type,
            "intent_confidence": intent.confidence,
            "attempts_used":    attempts_used,
        })

        elapsed_ms = int((time.monotonic() - wall_start) * 1000)
        logger.info(
            f"[CsvSupervisor] success rows={row_count} "
            f"attempts={attempts_used} elapsed_ms={elapsed_ms}"
        )

        return PipelineResult(
            generated_sql=validated_sql,
            schema_context_used=ctx.schema_context,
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


# ── CSV security guard ────────────────────────────────────────────────────────

def _csv_table_guard(sql: str, allowed_table: str) -> str | None:
    """
    Scan the generated SQL for table references and reject any that are not
    the allowed CSV table. This prevents the LLM from pivoting to system tables.

    Returns an error string if the guard fires, None if all references are safe.
    """
    import sqlglot
    from sqlglot import exp

    try:
        tree = sqlglot.parse_one(sql, dialect="postgres")
    except Exception:
        return None   # parse failure already caught in validation; skip guard

    allowed_lower = allowed_table.lower()
    for table_node in tree.find_all(exp.Table):
        tname = (table_node.name or "").lower()
        if tname and tname != allowed_lower:
            return (
                f"Query references table '{tname}' which is not part of the "
                f"uploaded CSV. Only '{allowed_table}' is accessible."
            )
    return None

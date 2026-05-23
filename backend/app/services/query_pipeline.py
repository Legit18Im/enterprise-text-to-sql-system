"""
Text-to-SQL query pipeline — Phase 3 (multi-agent).

This module is now a thin adapter between the route layer and the Supervisor.

Public interface is UNCHANGED:
    run_query(db, user_id, natural_query, db_config_id, max_rows) → QueryResponse
    get_query_history(db, user_id, db_config_id, limit) → list[QueryHistory]

Internal logic has moved to:
    app/core/supervisor.py              — orchestration + retry
    app/agents/intent_agent.py          — intent classification
    app/agents/schema_agent.py          — schema retrieval (ChromaDB)
    app/agents/sql_generation_agent.py  — SQL generation (Ollama)
    app/agents/sql_validation_agent.py  — SQL validation (sqlglot)
    app/agents/response_agent.py        — response formatting
"""

import time

from sqlalchemy.orm import Session

from app.db.models import QueryHistory
from app.db.session import get_db  # noqa: F401  (re-exported for route convenience)
from app.services.db_service import get_db_config, decrypt_db_password
from app.core.supervisor import Supervisor, SupervisorContext, PipelineResult
from app.schemas.query import QueryResponse


# ── Audit logging (pure DB operation — not an agent concern) ──────────────────

def _log_query(
    db: Session,
    user_id: int,
    db_config_id: int,
    natural_query: str,
    schema_context: str,
    generated_sql: str | None,
    query_status: str,
    error_message: str | None,
    row_count: int | None,
    execution_time_ms: int,
) -> QueryHistory:
    record = QueryHistory(
        user_id=user_id,
        db_config_id=db_config_id,
        natural_query=natural_query,
        generated_sql=generated_sql,
        schema_context=schema_context,
        status=query_status,
        error_message=error_message,
        row_count=row_count,
        execution_time_ms=execution_time_ms,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


# ── Pipeline entry point ──────────────────────────────────────────────────────

def run_query(
    db: Session,
    user_id: int,
    natural_query: str,
    db_config_id: int,
    max_rows: int = 500,
) -> QueryResponse:
    """
    Execute the full Text-to-SQL pipeline and return a QueryResponse.

    Delegates all reasoning to the Supervisor and its agents.
    This function's only responsibilities are:
      1. Resolve + decrypt the DB config (raises HTTP 404 on bad id).
      2. Build a SupervisorContext and call Supervisor.run().
      3. Write the audit log to PostgreSQL.
      4. Map PipelineResult → QueryResponse.
    """
    pipeline_start = time.monotonic()

    # ── Resolve DB config (raises HTTP 404 if not found / not owned) ──────────
    config = get_db_config(db, db_config_id, user_id)
    password = decrypt_db_password(config)

    # ── Run the multi-agent pipeline ──────────────────────────────────────────
    ctx = SupervisorContext(
        user_id=user_id,
        natural_query=natural_query,
        db_config=config,
        db_password=password,
        max_rows=max_rows,
    )

    result: PipelineResult = Supervisor().run(ctx)
    elapsed = int((time.monotonic() - pipeline_start) * 1000)

    # ── Audit log ─────────────────────────────────────────────────────────────
    record = _log_query(
        db=db,
        user_id=user_id,
        db_config_id=db_config_id,
        natural_query=natural_query,
        schema_context=result.schema_context_used,
        generated_sql=result.generated_sql or None,
        query_status=result.status,
        error_message=result.error,
        row_count=result.row_count if result.status == "success" else None,
        execution_time_ms=elapsed,
    )

    # ── Map to API response ───────────────────────────────────────────────────
    return QueryResponse(
        query_id=record.id,
        natural_query=natural_query,
        generated_sql=result.generated_sql,
        schema_context_used=result.schema_context_used,
        data=result.data,
        row_count=result.row_count,
        status=result.status,
        error=result.error,
        execution_time_ms=elapsed,
        created_at=record.created_at,
        # Multi-agent metadata (Phase 3 additions)
        intent_type=result.intent_type,
        intent_confidence=result.intent_confidence,
        attempts_used=result.attempts_used,
        clarification_message=result.clarification_message,
        column_names=result.column_names,
        truncated=result.truncated,
        summary=result.summary,
        from_cache=result.from_cache,
    )


# ── Query history ─────────────────────────────────────────────────────────────

def get_query_history(
    db: Session,
    user_id: int,
    db_config_id: int | None = None,
    limit: int = 50,
) -> list[QueryHistory]:
    """Return the most recent query history records for a user."""
    q = db.query(QueryHistory).filter(QueryHistory.user_id == user_id)
    if db_config_id is not None:
        q = q.filter(QueryHistory.db_config_id == db_config_id)
    return q.order_by(QueryHistory.created_at.desc()).limit(limit).all()

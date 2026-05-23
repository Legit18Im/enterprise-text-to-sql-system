"""
CSV routes — Phase 4.

POST /csv/upload          — upload and materialise a CSV/XLSX file
GET  /csv/tables          — list the current user's CSV tables
DELETE /csv/tables/{id}   — drop a CSV table and its metadata
POST /csv/query           — natural-language query over a CSV table
"""

import time

from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.deps import get_current_user
from app.db.models import User
from app.schemas.csv import (
    CsvUploadResponse,
    CsvTableListItem,
    CsvColumnInfo,
    CsvQueryRequest,
    CsvQueryResponse,
)
from app.services import csv_service
from app.core.csv_supervisor import CsvSupervisor, CsvSupervisorContext
import app.services.query_cache_service as cache_svc

router = APIRouter()

_MAX_UPLOAD_BYTES = 50 * 1024 * 1024   # 50 MB hard cap


@router.post(
    "/upload",
    response_model=CsvUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a CSV or XLSX file and materialise it as a queryable table",
)
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CsvUploadResponse:
    file_bytes = await file.read()

    if len(file_bytes) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the 50 MB upload limit ({len(file_bytes) / 1_048_576:.1f} MB).",
        )

    record = csv_service.upload_csv(
        db=db,
        user_id=current_user.id,
        file_bytes=file_bytes,
        original_filename=file.filename or "upload.csv",
    )

    import json
    col_defs = json.loads(record.column_definitions)

    return CsvUploadResponse(
        csv_table_id=record.id,
        table_name=record.table_name,
        original_filename=record.original_filename,
        row_count=record.row_count,
        column_count=record.column_count,
        columns=[
            CsvColumnInfo(name=c["name"], type=c["type"], nullable=c.get("nullable", True))
            for c in col_defs
        ],
        created_at=record.created_at,
    )


@router.get(
    "/tables",
    response_model=list[CsvTableListItem],
    summary="List all CSV tables belonging to the current user",
)
def list_tables(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list:
    return csv_service.list_csv_tables(db, current_user.id)


@router.delete(
    "/tables/{csv_table_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a CSV table and its PostgreSQL data",
)
def delete_table(
    csv_table_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    csv_service.delete_csv_table(db, csv_table_id, current_user.id)
    # Invalidate any cached queries for this table
    scope = cache_svc.make_scope_key(current_user.id, csv_table_id, "csv")
    cache_svc.invalidate_scope(scope)


@router.post(
    "/query",
    response_model=CsvQueryResponse,
    summary="Run a natural language query over an uploaded CSV table",
    response_description=(
        "Always returns HTTP 200. Check the `status` field: "
        "'success' | 'validation_failed' | 'execution_error' | "
        "'llm_error' | 'clarification_needed'"
    ),
)
def query_csv(
    payload: CsvQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CsvQueryResponse:
    pipeline_start = time.monotonic()

    # Resolve and validate ownership
    csv_table = csv_service.get_csv_table(db, payload.csv_table_id, current_user.id)

    schema_context = csv_service.build_schema_context(csv_table)
    schema_tables  = csv_service.build_schema_tables(csv_table)

    ctx = CsvSupervisorContext(
        user_id=current_user.id,
        natural_query=payload.query,
        csv_table_id=csv_table.id,
        csv_table_name=csv_table.table_name,
        schema_context=schema_context,
        schema_tables=schema_tables,
        max_rows=payload.max_rows,
    )

    result = CsvSupervisor().run(ctx)
    elapsed = int((time.monotonic() - pipeline_start) * 1000)

    query_id = f"csv-{csv_table.id}-{int(pipeline_start * 1000)}"

    return CsvQueryResponse(
        query_id=query_id,
        natural_query=payload.query,
        generated_sql=result.generated_sql,
        table_name=csv_table.table_name,
        data=result.data,
        row_count=result.row_count,
        status=result.status,
        error=result.error,
        execution_time_ms=elapsed,
        intent_type=result.intent_type,
        intent_confidence=result.intent_confidence,
        attempts_used=result.attempts_used,
        clarification_message=result.clarification_message,
        column_names=result.column_names,
        truncated=result.truncated,
        summary=result.summary,
        from_cache=result.from_cache,
    )

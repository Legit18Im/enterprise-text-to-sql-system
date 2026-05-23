from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.deps import get_current_user
from app.db.models import User
from app.schemas.query import QueryRequest, QueryResponse, QueryHistoryItem
from app.services.query_pipeline import run_query, get_query_history

router = APIRouter()


@router.post(
    "",
    response_model=QueryResponse,
    summary="Run a natural language query through the Text-to-SQL pipeline",
    response_description=(
        "Always returns HTTP 200. Inspect the `status` field: "
        "'success' | 'validation_failed' | 'execution_error' | 'llm_error' | 'blocked'"
    ),
)
def query(
    payload: QueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = run_query(
        db=db,
        user_id=current_user.id,
        natural_query=payload.query,
        db_config_id=payload.db_config_id,
        max_rows=payload.max_rows,
    )
    if result.status == "blocked":
        return JSONResponse(
            status_code=403,
            content={"status": "blocked", "reason": "Unsafe SQL operation detected"}
        )
    return result


@router.get(
    "/history",
    response_model=list[QueryHistoryItem],
    summary="Retrieve recent query history for the current user",
)
def history(
    db_config_id: Optional[int] = Query(None, description="Filter to a specific DB config"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list:
    return get_query_history(
        db=db,
        user_id=current_user.id,
        db_config_id=db_config_id,
        limit=limit,
    )

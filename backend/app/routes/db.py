from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.deps import get_current_user
from app.db.models import User
from app.schemas.db import (
    ConnectionTestRequest,
    ConnectionTestResponse,
    DatabaseConfigCreate,
    DatabaseConfigResponse,
    ExtractionResponse,
    SchemaSearchResponse,
    SchemaSearchResult,
)
from app.services.db_service import (
    create_db_config,
    get_user_db_configs,
    get_db_config,
    test_db_config,
)
from app.services.extraction_service import extract_and_store, search_schemas

router = APIRouter()


# ── Connection test (no stored config needed) ─────────────────────────────────

@router.post(
    "/test",
    response_model=ConnectionTestResponse,
    summary="Test a database connection without saving credentials",
)
def test_connection(
    payload: ConnectionTestRequest,
    _: User = Depends(get_current_user),
) -> ConnectionTestResponse:
    result = test_db_config(
        db_type=payload.db_type,
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=payload.password,
        driver=payload.driver,
    )
    return ConnectionTestResponse(**result)


# ── DB config CRUD ────────────────────────────────────────────────────────────

@router.post(
    "/configs",
    response_model=DatabaseConfigResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a new database configuration",
)
def create_config(
    payload: DatabaseConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DatabaseConfigResponse:
    config = create_db_config(db, current_user.id, payload)
    return config


@router.get(
    "/configs",
    response_model=list[DatabaseConfigResponse],
    summary="List all database configurations for the current user",
)
def list_configs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list:
    return get_user_db_configs(db, current_user.id)


# ── Metadata extraction ───────────────────────────────────────────────────────

@router.post(
    "/configs/{config_id}/extract",
    response_model=ExtractionResponse,
    summary="Extract schema metadata from a saved database configuration",
)
def extract_metadata(
    config_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExtractionResponse:
    config = get_db_config(db, config_id, current_user.id)
    return extract_and_store(db, config)


# ── Schema search ─────────────────────────────────────────────────────────────

@router.get(
    "/search",
    response_model=SchemaSearchResponse,
    summary="Semantic search over extracted schema metadata",
)
def search_schema(
    query: str = Query(..., min_length=2, description="Natural language search query"),
    db_config_id: Optional[int] = Query(None, description="Limit search to a specific DB config"),
    n_results: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
) -> SchemaSearchResponse:
    raw = search_schemas(
        user_id=current_user.id,
        query=query,
        db_config_id=db_config_id,
        n_results=n_results,
    )
    return SchemaSearchResponse(
        query=query,
        db_config_id=db_config_id,
        results=[SchemaSearchResult(**r) for r in raw],
    )

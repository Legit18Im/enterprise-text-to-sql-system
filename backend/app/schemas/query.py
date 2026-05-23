from pydantic import BaseModel, Field
from typing import Any, Optional
from datetime import datetime


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=2048, description="Natural language question")
    db_config_id: int = Field(..., description="ID of the saved database configuration to query")
    max_rows: int = Field(default=500, ge=1, le=5000, description="Maximum rows to return")


class ValidationDetail(BaseModel):
    passed: bool
    sql: str
    error: Optional[str] = None
    warnings: list[str] = []


class QueryResponse(BaseModel):
    query_id: int
    natural_query: str
    generated_sql: str
    schema_context_used: str
    data: list[dict[str, Any]]
    row_count: int
    status: str   # success | validation_failed | execution_error | llm_error | clarification_needed
    error: Optional[str] = None
    execution_time_ms: int
    created_at: datetime

    # Phase 3 — multi-agent metadata (optional; None for history items)
    intent_type: Optional[str] = None
    intent_confidence: Optional[int] = None
    attempts_used: Optional[int] = None
    clarification_message: Optional[str] = None
    column_names: list[str] = []
    truncated: bool = False
    summary: str = ""
    from_cache: bool = False

    class Config:
        from_attributes = True


class QueryHistoryItem(BaseModel):
    id: int
    natural_query: str
    generated_sql: Optional[str]
    status: str
    row_count: Optional[int]
    execution_time_ms: Optional[int]
    error_message: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True

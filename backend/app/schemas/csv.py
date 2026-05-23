from pydantic import BaseModel, Field
from typing import Any, Optional
from datetime import datetime


class CsvColumnInfo(BaseModel):
    name: str
    type: str       # TEXT | BIGINT | DOUBLE PRECISION | BOOLEAN | TIMESTAMP
    nullable: bool = True


class CsvUploadResponse(BaseModel):
    csv_table_id: int
    table_name: str
    original_filename: str
    row_count: int
    column_count: int
    columns: list[CsvColumnInfo]
    created_at: datetime

    class Config:
        from_attributes = True


class CsvTableListItem(BaseModel):
    id: int
    table_name: str
    original_filename: str
    row_count: int
    column_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class CsvQueryRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=2048,
                       description="Natural language question about the CSV data")
    csv_table_id: int = Field(..., description="ID returned from POST /csv/upload")
    max_rows: int = Field(default=500, ge=1, le=5000)


class CsvQueryResponse(BaseModel):
    query_id: str                    # "csv-{csv_table_id}-{timestamp}" — no DB record
    natural_query: str
    generated_sql: str
    table_name: str
    data: list[dict[str, Any]]
    row_count: int
    status: str
    error: Optional[str] = None
    execution_time_ms: int
    intent_type: Optional[str] = None
    intent_confidence: Optional[int] = None
    attempts_used: Optional[int] = None
    clarification_message: Optional[str] = None
    column_names: list[str] = []
    truncated: bool = False
    summary: str = ""
    from_cache: bool = False

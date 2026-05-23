from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


# ── DB Config ─────────────────────────────────────────────────────────────────

class DatabaseConfigCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    db_type: str = Field(..., pattern="^(mssql|postgresql|mysql)$")
    host: str = Field(..., min_length=1, max_length=256)
    port: int = Field(..., ge=1, le=65535)
    database: str = Field(..., min_length=1, max_length=256)
    username: str = Field(..., min_length=1, max_length=256)
    password: str = Field(..., min_length=1, max_length=256)  # plaintext on input
    driver: Optional[str] = Field(None, max_length=128)       # ODBC driver override


class DatabaseConfigResponse(BaseModel):
    id: int
    user_id: int
    name: str
    db_type: str
    host: str
    port: int
    database: str
    username: str
    driver: Optional[str]
    is_active: bool
    created_at: datetime
    last_extracted_at: Optional[datetime]

    class Config:
        from_attributes = True


# ── Connection test ────────────────────────────────────────────────────────────

class ConnectionTestRequest(BaseModel):
    db_type: str = Field(..., pattern="^(mssql|postgresql|mysql)$")
    host: str = Field(..., min_length=1, max_length=256)
    port: int = Field(..., ge=1, le=65535)
    database: str = Field(..., min_length=1, max_length=256)
    username: str = Field(..., min_length=1, max_length=256)
    password: str = Field(..., min_length=1, max_length=256)
    driver: Optional[str] = None


class ConnectionTestResponse(BaseModel):
    success: bool
    message: str
    latency_ms: Optional[float] = None


# ── Extracted schema ──────────────────────────────────────────────────────────

class ExtractedColumnSchema(BaseModel):
    column_name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool
    is_foreign_key: bool
    referenced_table: Optional[str]
    referenced_column: Optional[str]
    max_length: Optional[int]
    numeric_precision: Optional[int]
    column_default: Optional[str]
    ordinal_position: int

    class Config:
        from_attributes = True


class ExtractedTableSchema(BaseModel):
    id: int
    schema_name: str
    table_name: str
    row_count: Optional[int]
    columns: List[ExtractedColumnSchema]

    class Config:
        from_attributes = True


class ExtractionResponse(BaseModel):
    db_config_id: int
    tables_found: int
    tables_stored: int
    columns_stored: int
    indexed_in_chromadb: int
    skipped_empty_tables: int = 0  # tables with 0 columns — stored in PG, not indexed
    skipped_system_tables: int = 0 # tables that are skipped due to being system tables
    extracted_at: datetime


# ── Schema search ─────────────────────────────────────────────────────────────

class SchemaSearchResult(BaseModel):
    table: str
    schema_name: str
    document: str
    distance: float


class SchemaSearchResponse(BaseModel):
    query: str
    db_config_id: Optional[int]
    results: List[SchemaSearchResult]

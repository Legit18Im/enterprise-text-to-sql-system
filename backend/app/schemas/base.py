from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class HealthResponse(BaseModel):
    status: str
    checks: dict


class QueryRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)
    natural_query: str = Field(..., min_length=3, max_length=2048)
    dialect: Optional[str] = Field(default="PostgreSQL")


class QueryResponse(BaseModel):
    query_id: int
    tenant_id: str
    natural_query: str
    generated_sql: Optional[str]
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class SchemaUploadRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)
    table_name: str = Field(..., min_length=1, max_length=256)
    column_definitions: str = Field(..., min_length=1)
    description: Optional[str] = None


class SchemaUploadResponse(BaseModel):
    id: int
    tenant_id: str
    table_name: str
    created_at: datetime

    class Config:
        from_attributes = True

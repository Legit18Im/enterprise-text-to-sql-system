from sqlalchemy import (
    Boolean, Column, ForeignKey, Integer, SmallInteger,
    String, Text, DateTime, func,
)
from sqlalchemy.orm import relationship

from app.db.database import Base


# ── Phase 0 models ────────────────────────────────────────────────────────────

class QueryLog(Base):
    """Stores natural language queries and generated SQL."""

    __tablename__ = "query_logs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    natural_query = Column(Text, nullable=False)
    generated_sql = Column(Text, nullable=True)
    status = Column(String(32), default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class SchemaMetadata(Base):
    """Stores uploaded DB schema context per tenant."""

    __tablename__ = "schema_metadata"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    table_name = Column(String(256), nullable=False)
    column_definitions = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# ── Phase 1 models ────────────────────────────────────────────────────────────

class User(Base):
    """Application user / tenant account."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(256), unique=True, nullable=False, index=True)
    hashed_password = Column(String(256), nullable=False)
    full_name = Column(String(256), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    is_superuser = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    db_configs = relationship("DatabaseConfig", back_populates="owner", cascade="all, delete-orphan")


class DatabaseConfig(Base):
    """Connection details for a user's external database."""

    __tablename__ = "database_configs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(128), nullable=False)           # friendly label
    db_type = Column(String(32), nullable=False)         # mssql | postgresql | mysql
    host = Column(String(256), nullable=False)
    port = Column(Integer, nullable=False)
    database = Column(String(256), nullable=False)
    username = Column(String(256), nullable=False)
    encrypted_password = Column(Text, nullable=False)    # Fernet-encrypted
    driver = Column(String(128), nullable=True)          # ODBC driver for MSSQL
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_extracted_at = Column(DateTime(timezone=True), nullable=True)

    owner = relationship("User", back_populates="db_configs")
    tables = relationship("ExtractedTable", back_populates="db_config", cascade="all, delete-orphan")


class ExtractedTable(Base):
    """A table extracted from a user's external database."""

    __tablename__ = "extracted_tables"

    id = Column(Integer, primary_key=True, index=True)
    db_config_id = Column(Integer, ForeignKey("database_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    schema_name = Column(String(128), nullable=False, default="dbo")
    table_name = Column(String(256), nullable=False)
    row_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    db_config = relationship("DatabaseConfig", back_populates="tables")
    columns = relationship("ExtractedColumn", back_populates="table", cascade="all, delete-orphan")


class ExtractedColumn(Base):
    """A column belonging to an extracted table."""

    __tablename__ = "extracted_columns"

    id = Column(Integer, primary_key=True, index=True)
    table_id = Column(Integer, ForeignKey("extracted_tables.id", ondelete="CASCADE"), nullable=False, index=True)
    column_name = Column(String(256), nullable=False)
    data_type = Column(String(128), nullable=False)
    is_nullable = Column(Boolean, default=True, nullable=False)
    is_primary_key = Column(Boolean, default=False, nullable=False)
    is_foreign_key = Column(Boolean, default=False, nullable=False)
    referenced_table = Column(String(256), nullable=True)
    referenced_column = Column(String(256), nullable=True)
    max_length = Column(Integer, nullable=True)
    numeric_precision = Column(SmallInteger, nullable=True)
    column_default = Column(Text, nullable=True)
    ordinal_position = Column(Integer, nullable=False, default=0)

    table = relationship("ExtractedTable", back_populates="columns")


# ── Phase 2 models ────────────────────────────────────────────────────────────

class QueryHistory(Base):
    """
    Audit log for every query run through the Text-to-SQL pipeline.
    Tracks the full lifecycle: generation → validation → execution.
    """

    __tablename__ = "query_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    db_config_id = Column(
        Integer,
        ForeignKey("database_configs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    natural_query = Column(Text, nullable=False)
    generated_sql = Column(Text, nullable=True)
    schema_context = Column(Text, nullable=True)   # schema snippet passed to LLM
    status = Column(
        String(32),
        nullable=False,
        default="pending",
        index=True,
        # values: pending | success | validation_failed | execution_error | llm_error
    )
    error_message = Column(Text, nullable=True)
    row_count = Column(Integer, nullable=True)
    execution_time_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# ── Phase 4 models ────────────────────────────────────────────────────────────

class CsvTable(Base):
    """
    Tracks CSV files that have been uploaded and materialized as PostgreSQL tables.
    The actual table lives in the app's PostgreSQL under the name stored in
    `table_name`, isolated by the `csv_u{user_id}_` prefix.
    """

    __tablename__ = "csv_tables"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    table_name = Column(String(128), nullable=False, unique=True)  # PostgreSQL table name
    original_filename = Column(String(512), nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)     # SHA-256 of file bytes
    row_count = Column(Integer, nullable=False, default=0)
    column_count = Column(Integer, nullable=False, default=0)
    # JSON: [{"name": "col", "type": "TEXT", "nullable": true}, ...]
    column_definitions = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

"""
SQLValidationAgent — validate LLM-generated SQL before execution.

Delegates entirely to sql_service.validate_sql(). No logic duplicated.
Re-exports ValidationResult so the Supervisor only needs to import
from this module.
"""

import time
from app.agents.base import BaseAgent
from app.services.sql_service import validate_sql, ValidationResult


class SQLValidationAgent(BaseAgent):
    """
    Run the full validation pipeline (fence-stripping, refusal detection,
    sqlglot parsing, forbidden-statement check, SELECT * check) against
    a raw LLM output string.

    Returns a ValidationResult — never raises.
    """

    @property
    def name(self) -> str:
        return "SQLValidationAgent"

    def run(
        self,
        raw_sql: str,
        db_type: str,
        schema_tables: dict[str, set[str]] | None = None,
    ) -> ValidationResult:
        """
        Args:
            raw_sql:       Raw text from the LLM.
            db_type:       Database dialect key.
            schema_tables: Optional {table_name: {col_names}} for steps 7–8.
                           Pass None to skip schema-level checks (backward-compatible).
        """
        self.log_start(
            f"db_type={db_type} "
            f"schema_tables={len(schema_tables) if schema_tables else 0} "
            f"raw_preview={raw_sql[:60]!r}"
        )
        t_start = time.monotonic()

        result = validate_sql(raw_sql, db_type=db_type, schema_tables=schema_tables)

        val_ms = int((time.monotonic() - t_start) * 1000)
        self.logger.info(f"[{self.name}] TIMING: SQL validation took {val_ms}ms")

        if result.is_valid:
            self.log_done(f"valid=True warnings={len(result.warnings)}")
        else:
            self.log_warn(f"valid=False error={result.error!r}")

        return result

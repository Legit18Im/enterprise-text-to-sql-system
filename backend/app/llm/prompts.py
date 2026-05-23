import functools

"""
Prompt templates for Text-to-SQL generation.

All templates are pure string functions — no LLM calls happen here.
"""

# Dialect display names used in prompts
_DIALECT_LABELS = {
    "mssql":      "T-SQL (Microsoft SQL Server)",
    "postgresql": "PostgreSQL",
    "mysql":      "MySQL",
}

# Dialect-specific syntax tips injected into the prompt
_DIALECT_TIPS = {
    "mssql": (
        "- Use TOP N to limit rows (e.g. SELECT TOP 500 ...), NOT LIMIT.\n"
        "- Wrap identifiers with square brackets if they contain spaces or are reserved words.\n"
        "- Use GETDATE() for the current timestamp, not NOW().\n"
        "- String concatenation uses + operator."
    ),
    "postgresql": (
        "- Use LIMIT N to limit rows.\n"
        "- Use NOW() or CURRENT_TIMESTAMP for the current timestamp.\n"
        "- String concatenation uses || operator or CONCAT()."
    ),
    "mysql": (
        "- Use LIMIT N to limit rows.\n"
        "- Use NOW() for the current timestamp.\n"
        "- Wrap identifiers with backticks if needed."
    ),
}

@functools.lru_cache(maxsize=128)
def text_to_sql_prompt(
    natural_language_query: str,
    schema_context: str,
    dialect: str = "mssql",
) -> str:
    """
    Build a strict, dialect-aware prompt that converts a natural language
    question into a single SQL SELECT query.

    Args:
        natural_language_query: The user's question.
        schema_context:         Relevant schema extracted from ChromaDB.
        dialect:                One of: mssql | postgresql | mysql.
    """
    label = _DIALECT_LABELS.get(dialect, dialect.upper())
    tips = _DIALECT_TIPS.get(dialect, "")

    return f"""You are an expert {label} developer tasked with converting a natural \
language question into a single valid SQL query.

### Strict Rules — you MUST follow ALL of these:
1. Output ONLY the raw SQL query — no explanations, no markdown, no code fences.
2. NEVER use SELECT * — always list explicit column names.
3. NEVER generate DROP, DELETE, TRUNCATE, UPDATE, or INSERT statements.
4. Use ONLY the tables and columns defined in the Schema section below.
5. Qualify every column with a table alias to avoid ambiguity in JOINs.
6. Apply a row limit if the user does not specify one.
7. If the question cannot be answered with the available schema, output exactly:
   -- CANNOT_ANSWER: <brief reason>

### Dialect: {label}
{tips}

### Available Schema
{schema_context}

### User Question
{natural_language_query}

### SQL Query
"""

@functools.lru_cache(maxsize=128)
def text_to_sql_retry_prompt(
    natural_language_query: str,
    schema_context: str,
    dialect: str,
    failed_sql: str,
    validation_error: str,
    attempt: int,
) -> str:
    """
    Build a self-correction prompt used on retry attempts (attempt > 1).

    The LLM receives its previous (failing) SQL alongside the exact
    validation error so it can reason about and fix the problem.

    Args:
        failed_sql:        The SQL string that failed validation.
        validation_error:  The error message from the validation agent.
        attempt:           1-based attempt number (always >= 2 here).
    """
    label = _DIALECT_LABELS.get(dialect, dialect.upper())
    tips = _DIALECT_TIPS.get(dialect, "")

    return f"""You are an expert {label} developer. Your previous SQL attempt \
(attempt {attempt - 1}) failed validation. Read the error carefully and fix it.

### Original Question
{natural_language_query}

### Available Schema
{schema_context}

### Your Previous SQL (attempt {attempt - 1})
{failed_sql}

### Validation Error
{validation_error}

### Rules (same as before — all mandatory):
1. Output ONLY the raw SQL — no explanations, no markdown, no code fences.
2. NEVER use SELECT * — list explicit column names.
3. NEVER generate DROP, DELETE, TRUNCATE, UPDATE, or INSERT.
4. Use ONLY the tables and columns defined in the schema above.
5. Qualify every column with a table alias to avoid ambiguity.
6. Apply a row limit if the user does not specify one.
7. If the question cannot be answered, output: -- CANNOT_ANSWER: <reason>

### Dialect: {label}
{tips}

### Corrected SQL Query (attempt {attempt})
"""


def schema_description_prompt(raw_ddl: str) -> str:
    """
    Ask the LLM to produce a plain-English description of a table from its DDL.
    """
    return f"""Analyse the following SQL DDL and provide a concise plain-English
description of the table, its purpose, and its most important columns.
Output ONLY the description — no markdown, no code fences.

### DDL
{raw_ddl}

### Description
"""

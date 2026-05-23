"""
SQL validation service — Phase 4 (enhanced).

Validation steps:
  1. Clean LLM output artefacts (markdown fences, prose).
  2. Detect LLM refusals (-- CANNOT_ANSWER).
  3. Parse with sqlglot; surface syntax errors.
  4. Reject multiple statements.
  5. Reject forbidden statement types (DROP, DELETE, TRUNCATE, UPDATE, INSERT …).
  6. Reject SELECT *.
  7. [Optional] Verify tables exist in the known schema.
  8. [Optional] Verify qualified column references exist on their tables.
  9. [Advisory] GROUP BY advisory warnings.

Steps 7–8 require schema_tables (dict[table_name, set[col_names]]).
If schema_tables is None or empty, those steps are skipped silently.
Step 9 is always warning-only — never a hard rejection.
"""

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from app.utils.helpers import clean_sql

# ── Constants ─────────────────────────────────────────────────────────────────

_FORBIDDEN_NODE_TYPES = (
    exp.Drop,
    exp.Delete,
    exp.TruncateTable,
    exp.Update,
    exp.Insert,
    exp.Create,
    exp.Alter,
    exp.Command,       # catches EXEC, xp_cmdshell, etc.
)

_SQLGLOT_DIALECT: dict[str, str] = {
    "mssql":      "tsql",
    "postgresql": "postgres",
    "mysql":      "mysql",
    "csv":        "postgres",   # CSV tables live in PostgreSQL
}

_CANNOT_ANSWER_RE = re.compile(r"--\s*CANNOT_ANSWER", re.IGNORECASE)


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class ValidationResult:
    is_valid: bool
    sql: str
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


# ── Public entry point ────────────────────────────────────────────────────────

def validate_sql(
    raw_output: str,
    db_type: str = "mssql",
    schema_tables: dict[str, set[str]] | None = None,
) -> ValidationResult:
    """
    Full validation pipeline for LLM-generated SQL.

    Args:
        raw_output:    Raw text from the LLM (may contain fences, prose).
        db_type:       One of: mssql | postgresql | mysql | csv.
        schema_tables: Optional {table_name_lower: {col_name_lower}} mapping.
                       When provided, steps 7–8 are executed.

    Returns:
        ValidationResult — never raises.
    """
    warnings: list[str] = []

    # ── Step 1: clean ─────────────────────────────────────────────────────────
    sql = clean_sql(raw_output)
    if not sql:
        return ValidationResult(is_valid=False, sql=sql,
                                error="LLM returned an empty response.")

    # ── Step 2: LLM refusal ───────────────────────────────────────────────────
    if _CANNOT_ANSWER_RE.search(sql):
        reason = sql.split(":", 1)[-1].strip() if ":" in sql else "unknown reason"
        return ValidationResult(is_valid=False, sql=sql,
                                error=f"The model could not answer this question: {reason}")

    # ── Step 3: parse ─────────────────────────────────────────────────────────
    dialect = _SQLGLOT_DIALECT.get(db_type, "tsql")
    try:
        statements = sqlglot.parse(sql, dialect=dialect,
                                   error_level=sqlglot.ErrorLevel.RAISE)
    except sqlglot.errors.ParseError as exc:
        return ValidationResult(is_valid=False, sql=sql,
                                error=f"SQL syntax error: {exc}")

    if not statements:
        return ValidationResult(is_valid=False, sql=sql,
                                error="No valid SQL statement found in LLM output.")

    # ── Step 4: single statement only ────────────────────────────────────────
    if len(statements) > 1:
        return ValidationResult(
            is_valid=False, sql=sql,
            error=(f"LLM generated {len(statements)} statements. "
                   "Only a single SELECT query is allowed."))

    tree = statements[0]

    # ── Step 5: forbidden statement types ────────────────────────────────────
    if isinstance(tree, _FORBIDDEN_NODE_TYPES):
        stmt_type = type(tree).__name__.upper()
        return ValidationResult(
            is_valid=False, sql=sql,
            error=(f"Statement type '{stmt_type}' is not permitted. "
                   "Only SELECT queries are allowed."))

    # ── Step 6: SELECT * ─────────────────────────────────────────────────────
    if list(tree.find_all(exp.Star)):
        return ValidationResult(
            is_valid=False, sql=sql,
            error=("SELECT * is not allowed. "
                   "The model must specify explicit column names."))

    # ── Step 7: table existence ───────────────────────────────────────────────
    if schema_tables:
        err = _check_table_existence(tree, schema_tables)
        if err:
            return ValidationResult(is_valid=False, sql=sql, error=err)

    # ── Step 8: column existence (qualified refs only) ────────────────────────
    if schema_tables:
        err = _check_column_existence(tree, schema_tables)
        if err:
            return ValidationResult(is_valid=False, sql=sql, error=err)

    # ── Step 9: GROUP BY advisory (warning-only) ──────────────────────────────
    warnings.extend(_check_group_by(tree))

    # ── Row limit advisory ────────────────────────────────────────────────────
    has_limit = bool(tree.find(exp.Limit)) or bool(tree.find(exp.Fetch))
    if not has_limit:
        warnings.append(
            "No row limit in the generated SQL. "
            "The pipeline will enforce max_rows at the application layer.")

    return ValidationResult(is_valid=True, sql=sql, warnings=warnings)


# ── Schema validation helpers ─────────────────────────────────────────────────

def _build_alias_map(tree: exp.Expression) -> dict[str, str]:
    """
    Walk the AST and return {alias_lower: table_name_lower} for every
    table that appears with an alias.  Tables without aliases map to
    themselves so lookups always succeed.

    Example:  FROM orders AS o  →  {'o': 'orders', 'orders': 'orders'}
    """
    alias_map: dict[str, str] = {}
    for table_node in tree.find_all(exp.Table):
        tname = (table_node.name or "").lower()
        if not tname:
            continue
        # alias_or_name returns the alias when set, otherwise the table name
        alias = (table_node.alias or tname).lower()
        alias_map[alias] = tname
        alias_map[tname] = tname   # allow unaliased references too
    return alias_map


def _check_table_existence(
    tree: exp.Expression,
    schema_tables: dict[str, set[str]],
) -> str | None:
    """
    Verify every base table referenced in the SQL exists in schema_tables.
    Returns an error string on the first violation, or None if all pass.
    """
    valid = {t.lower() for t in schema_tables}
    for table_node in tree.find_all(exp.Table):
        tname = (table_node.name or "").lower()
        if not tname or tname in ("dual",):   # ignore special pseudo-tables
            continue
        if tname not in valid:
            return (f"Table '{tname}' is not in the available schema. "
                    f"Available: {', '.join(sorted(valid)) or '(none)'}.")
    return None


def _check_column_existence(
    tree: exp.Expression,
    schema_tables: dict[str, set[str]],
) -> str | None:
    """
    Verify qualified column references (alias.column or table.column) against
    schema_tables, resolving aliases to actual table names first.

    Unqualified columns are skipped — we cannot safely resolve them without
    a full schema-resolution pass.

    Returns an error string on the first violation, or None if all pass.
    """
    schema_lower: dict[str, set[str]] = {
        t.lower(): {c.lower() for c in cols}
        for t, cols in schema_tables.items()
    }
    alias_map = _build_alias_map(tree)

    for col_node in tree.find_all(exp.Column):
        raw_table = col_node.table
        if not raw_table:
            continue   # unqualified — skip
        alias = raw_table.lower()
        # Resolve alias → actual table name; skip if we can't resolve
        actual_table = alias_map.get(alias)
        if actual_table is None:
            continue
        cname = (col_node.name or "").lower()
        if not cname:
            continue
        table_cols = schema_lower.get(actual_table)
        if table_cols is not None and cname not in table_cols:
            return (f"Column '{cname}' does not exist on table '{actual_table}'. "
                    f"Available columns: {', '.join(sorted(table_cols)) or '(none)'}.")
    return None


def _check_group_by(tree: exp.Expression) -> list[str]:
    """
    Advisory GROUP BY warnings.

    Rule A: If aggregate functions are used in SELECT without a GROUP BY,
            the query will return a single summary row — warn in case it
            was unintended.
    Rule B: If a GROUP BY is present but SELECT contains no aggregate
            functions, the GROUP BY is redundant (warn).
    """
    warnings: list[str] = []

    # Collect all SELECT nodes at the top level (avoid descending into subqueries)
    # sqlglot represents the top-level as a Select node
    for select_node in _top_level_selects(tree):
        has_agg = bool(select_node.find(exp.AggFunc))
        has_group = bool(select_node.find(exp.Group))

        if has_agg and not has_group:
            # Check if there are non-aggregate columns too — pure aggregation is fine
            non_agg_cols = [
                e for e in select_node.expressions
                if not e.find(exp.AggFunc) and not isinstance(e, exp.Star)
            ]
            if non_agg_cols:
                col_names = [str(c).strip() for c in non_agg_cols[:3]]
                warnings.append(
                    f"SELECT contains aggregates and non-aggregate columns "
                    f"({', '.join(col_names)}) but no GROUP BY. "
                    "Results may be incorrect.")

        elif has_group and not has_agg:
            warnings.append(
                "GROUP BY is present but no aggregate functions were found. "
                "The GROUP BY clause may be redundant.")

    return warnings


def _top_level_selects(tree: exp.Expression) -> list[exp.Select]:
    """Return direct Select nodes, not those nested inside subqueries."""
    if isinstance(tree, exp.Select):
        return [tree]
    results: list[exp.Select] = []
    for child in tree.args.values():
        if isinstance(child, exp.Select):
            results.append(child)
        elif isinstance(child, list):
            for item in child:
                if isinstance(item, exp.Select):
                    results.append(item)
    return results

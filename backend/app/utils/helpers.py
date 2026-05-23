import re
import hashlib


def sanitize_tenant_id(tenant_id: str) -> str:
    """
    Ensure tenant_id contains only alphanumerics, hyphens, and underscores.
    Raises ValueError for invalid formats.
    """
    if not re.match(r"^[a-zA-Z0-9_-]+$", tenant_id):
        raise ValueError(
            f"Invalid tenant_id '{tenant_id}'. "
            "Only alphanumerics, hyphens, and underscores are allowed."
        )
    return tenant_id.lower()


def hash_query(query: str) -> str:
    """Return a SHA-256 hex digest of a query string (for cache keys)."""
    return hashlib.sha256(query.strip().lower().encode()).hexdigest()


def clean_sql(raw_sql: str) -> str:
    """
    Strip markdown code fences that the LLM sometimes wraps around SQL output.
    e.g.  ```sql\nSELECT ...\n```  →  SELECT ...
    """
    raw_sql = raw_sql.strip()
    # Remove leading ```sql or ``` fence
    raw_sql = re.sub(r"^```(?:sql)?\s*", "", raw_sql, flags=re.IGNORECASE)
    # Remove trailing ``` fence
    raw_sql = re.sub(r"\s*```$", "", raw_sql)
    return raw_sql.strip()


def truncate(text: str, max_chars: int = 500) -> str:
    """Truncate text with an ellipsis for logging / display."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"

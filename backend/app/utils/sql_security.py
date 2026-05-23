import re
import logging

logger = logging.getLogger(__name__)

FORBIDDEN_KEYWORDS = [
    "DROP", "DELETE", "UPDATE", "INSERT", "ALTER",
    "TRUNCATE", "EXEC", "MERGE", "CREATE"
]

def is_safe_sql(sql: str) -> bool:
    """
    Validates if a SQL query is read-only and safe to execute.
    Rejects queries containing DML/DDL keywords.
    Ensures SQL comments and whitespace tricks are normalized before validation.
    """
    if not sql:
        return False
        
    # Remove multi-line comments (/* ... */)
    s = re.sub(r'/\*.*?\*/', ' ', sql, flags=re.DOTALL)
    
    # Remove single-line comments (-- ...)
    s = re.sub(r'--.*$', ' ', s, flags=re.MULTILINE)
    
    # Remove single-quoted strings to prevent false positives or tricks
    s = re.sub(r"'(?:''|[^'])*'", ' ', s)
    
    # Remove double-quoted identifiers to prevent false positives
    s = re.sub(r'"(?:""|[^"])*"', ' ', s)
    
    # Normalize whitespace and convert to uppercase for checking
    s = re.sub(r'\s+', ' ', s).upper().strip()
    
    # Check for forbidden keywords using word boundaries
    for keyword in FORBIDDEN_KEYWORDS:
        if re.search(rf'\b{keyword}\b', s):
            return False
            
    return True

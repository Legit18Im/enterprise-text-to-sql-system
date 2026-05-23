"""
Query cache service — Phase 4.

Two-tier lookup:
  1. Exact match  — SHA-256 of the normalised query string (O(1)).
  2. Fuzzy match  — rapidfuzz.fuzz.token_set_ratio over all entries in the
                    same scope (user × db/csv). Threshold: settings.QUERY_CACHE_FUZZY_THRESHOLD.

Cache scope key format:
  DB   queries: "db:{user_id}:{db_config_id}"
  CSV  queries: "csv:{user_id}:{csv_table_id}"

Entries expire after settings.QUERY_CACHE_TTL_SECONDS (lazy eviction on lookup).
The store is in-memory: fast, zero infra, does NOT survive process restarts.
"""

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings

try:
    from rapidfuzz import fuzz as _fuzz
    _RAPIDFUZZ_AVAILABLE = True
except ImportError:              # pragma: no cover
    _RAPIDFUZZ_AVAILABLE = False

logger = logging.getLogger("parseqri.cache")


# ── Data structures ───────────────────────────────────────────────────────────

@dataclass
class CacheEntry:
    query_normalised: str
    generated_sql: str
    data: list[dict[str, Any]]
    row_count: int
    column_names: list[str]
    truncated: bool
    summary: str
    intent_type: str
    intent_confidence: int
    attempts_used: int
    created_at: float = field(default_factory=time.monotonic)

    def is_expired(self) -> bool:
        return (time.monotonic() - self.created_at) > settings.QUERY_CACHE_TTL_SECONDS


@dataclass
class CacheHit:
    entry: CacheEntry
    match_type: str   # "exact" | "fuzzy"
    similarity: float  # 100.0 for exact, rapidfuzz score for fuzzy


# ── Internal store ────────────────────────────────────────────────────────────
# { scope_key: { query_hash: CacheEntry } }

_store: dict[str, dict[str, CacheEntry]] = {}


# ── Public API ────────────────────────────────────────────────────────────────

def make_scope_key(user_id: int, resource_id: int, resource_type: str = "db") -> str:
    """Build the cache scope key for a (user, database/csv) pair."""
    return f"{resource_type}:{user_id}:{resource_id}"


def _normalise(query: str) -> str:
    """Lowercase, strip, collapse whitespace."""
    return " ".join(query.lower().split())


def _hash(normalised: str) -> str:
    return hashlib.sha256(normalised.encode()).hexdigest()


def lookup(scope_key: str, query: str) -> CacheHit | None:
    """
    Two-tier cache lookup.

    Returns a CacheHit or None. Expired entries are evicted during lookup.
    """
    scope = _store.get(scope_key)
    if not scope:
        return None

    normalised = _normalise(query)
    exact_key = _hash(normalised)

    # ── Tier 1: exact hash match ──────────────────────────────────────────────
    entry = scope.get(exact_key)
    if entry is not None:
        if entry.is_expired():
            del scope[exact_key]
            logger.debug(f"[Cache] expired exact entry evicted scope={scope_key}")
        else:
            logger.info(f"[Cache] exact hit scope={scope_key}")
            return CacheHit(entry=entry, match_type="exact", similarity=100.0)

    # ── Tier 2: fuzzy match ───────────────────────────────────────────────────
    if not _RAPIDFUZZ_AVAILABLE:
        return None

    threshold = settings.QUERY_CACHE_FUZZY_THRESHOLD
    best_hit: CacheHit | None = None
    best_score = 0.0
    expired_keys: list[str] = []

    for key, candidate in scope.items():
        if candidate.is_expired():
            expired_keys.append(key)
            continue
        score = _fuzz.token_set_ratio(normalised, candidate.query_normalised)
        if score >= threshold and score > best_score:
            best_score = score
            best_hit = CacheHit(entry=candidate, match_type="fuzzy", similarity=score)

    # Evict expired entries found during the scan
    for key in expired_keys:
        del scope[key]

    if best_hit:
        logger.info(
            f"[Cache] fuzzy hit scope={scope_key} "
            f"similarity={best_score:.1f}"
        )

    return best_hit


def store(scope_key: str, query: str, entry_data: dict[str, Any]) -> None:
    """
    Persist a successful query result to the cache.

    entry_data must contain the keys matching CacheEntry fields
    (generated_sql, data, row_count, column_names, truncated, summary,
    intent_type, intent_confidence, attempts_used).
    """
    normalised = _normalise(query)
    key = _hash(normalised)

    entry = CacheEntry(
        query_normalised=normalised,
        **entry_data,
    )

    if scope_key not in _store:
        _store[scope_key] = {}

    _store[scope_key][key] = entry
    logger.info(
        f"[Cache] stored scope={scope_key} "
        f"entries={len(_store[scope_key])}"
    )


def invalidate_scope(scope_key: str) -> int:
    """Remove all entries for a scope (e.g., when a CSV table is replaced)."""
    count = len(_store.pop(scope_key, {}))
    if count:
        logger.info(f"[Cache] invalidated scope={scope_key} removed={count}")
    return count


def stats() -> dict[str, Any]:
    """Return cache statistics for the health/debug endpoint."""
    total_entries = sum(len(v) for v in _store.values())
    return {
        "scopes": len(_store),
        "total_entries": total_entries,
        "fuzzy_available": _RAPIDFUZZ_AVAILABLE,
        "ttl_seconds": settings.QUERY_CACHE_TTL_SECONDS,
        "fuzzy_threshold": settings.QUERY_CACHE_FUZZY_THRESHOLD,
    }

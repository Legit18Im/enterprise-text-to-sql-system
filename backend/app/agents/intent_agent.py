"""
IntentAgent — classify the user's natural language query.

Uses keyword heuristics (no LLM call) so it adds zero latency.
Returns an intent type and a 0-100 confidence score.

Intent types:
    aggregation  — COUNT, SUM, AVG, totals
    filter       — WHERE conditions, specific subsets
    join         — cross-table / relational queries
    comparison   — side-by-side values, differences
    time_series  — trends, date-range, periodic data
    lookup       — simple row retrieval, listings
    unknown      — no recognisable pattern
"""

import time
from dataclasses import dataclass

from app.agents.base import BaseAgent


# ── Pattern registry ──────────────────────────────────────────────────────────
# Each intent maps to a list of trigger phrases. Phrase order does not matter.

_INTENT_KEYWORDS: dict[str, list[str]] = {
    "aggregation": [
        "total", "sum", "count", "how many", "how much",
        "average", "avg", "mean", "max", "maximum",
        "min", "minimum", "aggregate", "per ", "group by",
    ],
    "filter": [
        "where", "only", "filter", "whose", "which",
        "having", "with status", "with type", "that have",
        "that are", "excluding", "except",
    ],
    "join": [
        "join", "related to", "associated with", "linked to",
        "along with", "together with", "and their", "with their",
        "belonging to",
    ],
    "comparison": [
        "compare", "versus", " vs ", "difference between",
        "more than", "less than", "greater than", "smaller than",
        "higher than", "lower than", "between", "rank",
    ],
    "time_series": [
        "trend", "over time", "monthly", "daily", "weekly", "yearly",
        "last month", "last week", "last year", "this month",
        "past ", "recent", "since ", "from ", "by date",
    ],
    "lookup": [
        "show", "list", "get", "find", "display", "fetch",
        "give me", "what is", "who is", "retrieve", "select",
    ],
}

# Minimum confidence threshold below which the Supervisor requests clarification
CLARIFICATION_THRESHOLD = 60

# Confidence levels based on number of keyword matches for the winning intent
_CONFIDENCE_BY_MATCHES: dict[int, int] = {
    0: 40,   # no match  → unknown
    1: 75,   # solid match
    2: 85,   # strong match
    3: 95,   # very strong match
}
_CONFIDENCE_MANY_MATCHES = 98   # 4+ matches


@dataclass
class IntentResult:
    intent_type: str       # one of the keys in _INTENT_KEYWORDS, or "unknown"
    confidence: int        # 0-100
    clarification_needed: bool
    clarification_message: str | None


class IntentAgent(BaseAgent):
    """
    Classify intent using keyword pattern matching.

    Decision rules:
      1. Count keyword hits per intent in the lowercased query.
      2. The intent with the most hits wins.
      3. Ties go to whichever intent appears first in _INTENT_KEYWORDS.
      4. Zero matches → "unknown" at confidence 40.
      5. Short queries (< 4 words) lose 20 confidence points.
      6. confidence < CLARIFICATION_THRESHOLD → clarification_needed = True.
    """

    @property
    def name(self) -> str:
        return "IntentAgent"

    def run(self, query: str) -> IntentResult:
        self.log_start(f"query={query!r:.60}")
        t_start = time.monotonic()

        query_lower = query.lower()
        scores: dict[str, int] = {intent: 0 for intent in _INTENT_KEYWORDS}

        for intent, phrases in _INTENT_KEYWORDS.items():
            for phrase in phrases:
                if phrase in query_lower:
                    scores[intent] += 1

        best_intent = max(scores, key=scores.get)
        best_score = scores[best_intent]

        if best_score == 0:
            result = IntentResult(
                intent_type="unknown",
                confidence=40,
                clarification_needed=True,
                clarification_message=(
                    "I couldn't determine what you'd like to query. "
                    "Try rephrasing with specific terms like 'show', 'count', "
                    "'total', 'compare', or 'find'."
                ),
            )
            intent_ms = int((time.monotonic() - t_start) * 1000)
            self.logger.info(f"[{self.name}] TIMING: Intent detection took {intent_ms}ms")
            self.log_done(f"intent=unknown confidence=40 (no keyword matches)")
            return result

        # Confidence uses total keyword evidence across ALL intents, not just the
        # winner. A query that triggers multiple keywords — even across categories
        # — is more descriptive and understood with higher certainty.
        total_matches = sum(scores.values())
        if total_matches >= 4:
            confidence = _CONFIDENCE_MANY_MATCHES
        else:
            confidence = _CONFIDENCE_BY_MATCHES.get(total_matches, 40)

        # Penalise very short queries
        word_count = len(query.split())
        if word_count < 3:
            confidence = max(confidence - 10, 40)

        clarification_needed = confidence < CLARIFICATION_THRESHOLD
        clarification_message = (
            f"Your query looks like a '{best_intent}' request, but I'm not "
            "confident enough to proceed. Could you provide more detail? "
            "For example, mention specific tables, columns, or conditions."
        ) if clarification_needed else None

        result = IntentResult(
            intent_type=best_intent,
            confidence=confidence,
            clarification_needed=clarification_needed,
            clarification_message=clarification_message,
        )
        intent_ms = int((time.monotonic() - t_start) * 1000)
        self.logger.info(f"[{self.name}] TIMING: Intent detection took {intent_ms}ms")
        self.log_done(f"intent={best_intent} confidence={confidence}")
        return result

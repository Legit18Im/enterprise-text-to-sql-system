"""
ResponseFormattingAgent — shape raw query results into a clean response.

Purely deterministic: no LLM calls, no I/O. Receives data from the
MSSQL connector and produces a structured FormattedResponse that the
Supervisor maps to a QueryResponse.
"""

from dataclasses import dataclass, field

from app.agents.base import BaseAgent


@dataclass
class FormattedResponse:
    data: list[dict]
    row_count: int
    column_names: list[str]
    truncated: bool         # True when row_count == max_rows (result may be incomplete)
    summary: str            # human-readable one-liner


class ResponseFormattingAgent(BaseAgent):
    """
    Post-process raw result rows into a structured, API-ready response.

    Responsibilities:
    - Extract column names from the first row.
    - Flag whether the result was truncated by max_rows.
    - Generate a summary sentence describing the result set.
    """

    @property
    def name(self) -> str:
        return "ResponseFormattingAgent"

    def run(
        self,
        data: list[dict],
        max_rows: int,
        generated_sql: str,
        intent_type: str,
    ) -> FormattedResponse:
        row_count = len(data)
        column_names = list(data[0].keys()) if data else []
        truncated = row_count == max_rows

        summary = _build_summary(
            row_count=row_count,
            column_names=column_names,
            intent_type=intent_type,
            truncated=truncated,
        )

        self.log_done(
            f"rows={row_count} cols={len(column_names)} "
            f"truncated={truncated}"
        )
        return FormattedResponse(
            data=data,
            row_count=row_count,
            column_names=column_names,
            truncated=truncated,
            summary=summary,
        )


def _build_summary(
    row_count: int,
    column_names: list[str],
    intent_type: str,
    truncated: bool,
) -> str:
    if row_count == 0:
        return "The query returned no results."

    col_str = (
        ", ".join(column_names[:4]) + (f" and {len(column_names) - 4} more" if len(column_names) > 4 else "")
    ) if column_names else "data"

    base = f"Returned {row_count} row{'s' if row_count != 1 else ''} with columns: {col_str}."

    if truncated:
        base += " Results may be truncated — consider adding filters."

    intent_hints = {
        "aggregation":  " Aggregated values are included in the result.",
        "time_series":  " Results are ordered chronologically.",
        "comparison":   " Values are ready for comparison.",
    }
    base += intent_hints.get(intent_type, "")

    return base

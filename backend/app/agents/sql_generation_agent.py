"""
SQLGenerationAgent — call the local LLM to generate a SQL query.

On the first attempt it uses the standard prompt.
On retry attempts it uses the retry prompt, which feeds the previous
failed SQL and the validation error back to the model so it can
self-correct.
"""

import time
from dataclasses import dataclass

from app.agents.base import BaseAgent
from app.llm.ollama_client import generate_response, OllamaError
from app.llm.prompts import text_to_sql_prompt, text_to_sql_retry_prompt


@dataclass
class SQLGenerationResult:
    raw_sql: str          # exactly what the LLM returned (un-cleaned)
    attempt: int          # 1-based attempt number
    prompt_used: str      # full prompt string (useful for debugging)


class SQLGenerationAgent(BaseAgent):
    """
    Generate a SQL query via Ollama.

    Accepts an optional (failed_sql, validation_error) pair so the
    Supervisor can pass previous failure context on retry calls.

    Raises:
        OllamaError — propagated to the Supervisor for logging.
    """

    @property
    def name(self) -> str:
        return "SQLGenerationAgent"

    def run(
        self,
        natural_query: str,
        schema_context: str,
        db_type: str,
        attempt: int = 1,
        failed_sql: str | None = None,
        validation_error: str | None = None,
    ) -> SQLGenerationResult:
        self.log_start(f"attempt={attempt} db_type={db_type}")

        is_retry = attempt > 1 and failed_sql is not None and validation_error is not None

        prompt_start = time.monotonic()
        if is_retry:
            prompt = text_to_sql_retry_prompt(
                natural_language_query=natural_query,
                schema_context=schema_context,
                dialect=db_type,
                failed_sql=failed_sql,
                validation_error=validation_error,
                attempt=attempt,
            )
        else:
            prompt = text_to_sql_prompt(
                natural_language_query=natural_query,
                schema_context=schema_context,
                dialect=db_type,
            )
        prompt_ms = int((time.monotonic() - prompt_start) * 1000)
        self.logger.info(f"[{self.name}] TIMING: Prompt construction took {prompt_ms}ms")

        prompt_len = len(prompt)
        estimated_tokens = prompt_len // 4
        from app.core.config import settings
        self.logger.info(f"[{self.name}] Active Model: {settings.OLLAMA_MODEL}, Prompt length: {prompt_len} chars, Estimated Tokens: {estimated_tokens}")

        inference_start = time.monotonic()
        raw_sql = generate_response(prompt)   # raises OllamaError on failure
        inference_ms = int((time.monotonic() - inference_start) * 1000)
        self.logger.info(f"[{self.name}] TIMING: Ollama total inference took {inference_ms}ms (Attempt {attempt})")

        self.logger.debug(f"[DEBUG] final prompt sent to LLM:\n{prompt}")

        self.log_done(
            f"attempt={attempt} sql_preview={raw_sql[:60]!r}"
        )
        return SQLGenerationResult(
            raw_sql=raw_sql,
            attempt=attempt,
            prompt_used=prompt,
        )

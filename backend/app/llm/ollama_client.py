import requests
import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("parseqri.ollama")
logger.info(
    "[Startup] Ollama initialized - "
    f"model: {settings.OLLAMA_MODEL}, "
    f"endpoint: {settings.OLLAMA_BASE_URL}, "
    "config: temperature=0, num_predict=120, top_p=0.9, num_ctx=2048, num_thread=8"
)

GENERATE_ENDPOINT = "/api/generate"


class OllamaError(Exception):
    """Raised when Ollama returns a non-200 response or times out."""


def generate_response(
    prompt: str,
    model: Optional[str] = None,
    timeout: int = 120,
) -> str:
    """
    Send a prompt to the local Ollama instance and return the response text.

    Args:
        prompt:  The input prompt string.
        model:   Override the model name (defaults to settings.OLLAMA_MODEL).
        timeout: HTTP request timeout in seconds.

    Returns:
        The LLM response as a plain string.

    Raises:
        OllamaError: On HTTP errors or unexpected response structure.
    """
    import time
    
    url = f"{settings.OLLAMA_BASE_URL}{GENERATE_ENDPOINT}"
    payload = {
        "model": model or settings.OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_predict": 120,
            "top_p": 0.9,
            "num_ctx": 2048,
            "num_thread": 8
        }
    }

    try:
        req_start = time.monotonic()
        logger.info(f"[Ollama] Request start. Model: {payload['model']}, Payload chars: {len(prompt)}")
        response = requests.post(url, json=payload, timeout=timeout)
        first_response_ms = int((time.monotonic() - req_start) * 1000)
        logger.info(f"[Ollama] First response latency (stream=False): {first_response_ms}ms")
        response.raise_for_status()
    except requests.exceptions.Timeout:
        raise OllamaError(f"Ollama request timed out after {timeout}s")
    except requests.exceptions.ConnectionError:
        raise OllamaError(
            f"Could not connect to Ollama at {settings.OLLAMA_BASE_URL}. "
            "Is Ollama running? Run: ollama serve"
        )
    except requests.exceptions.HTTPError as exc:
        raise OllamaError(f"Ollama HTTP error: {exc.response.status_code} — {exc.response.text}")

    data = response.json()
    if "response" not in data:
        raise OllamaError(f"Unexpected Ollama response format: {data}")

    return data["response"].strip()

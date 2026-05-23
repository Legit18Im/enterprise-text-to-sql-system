#!/usr/bin/env python3
"""
Smoke test: send a prompt to the local Ollama instance and print the response.

Usage (from the backend/ directory):
    python scripts/test_ollama.py

Ensure Ollama is running:
    ollama serve
    ollama pull deepseek-coder:6.7b
"""

import sys
import os

# Allow imports from the backend package root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load .env before importing settings
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

from app.llm.ollama_client import generate_response, OllamaError
from app.llm.prompts import text_to_sql_prompt

TEST_SCHEMA = """
Table: orders
Columns:
  - id          INTEGER PRIMARY KEY
  - customer_id INTEGER NOT NULL
  - total_amount NUMERIC(10, 2)
  - status      VARCHAR(32)   -- 'pending' | 'shipped' | 'delivered'
  - created_at  TIMESTAMP
"""

TEST_QUESTION = "How many delivered orders are there in total?"


def main():
    print("=" * 60)
    print("ParseQRi — Ollama smoke test")
    print("=" * 60)

    prompt = text_to_sql_prompt(
        natural_language_query=TEST_QUESTION,
        schema_context=TEST_SCHEMA,
    )

    print(f"\nPrompt sent to Ollama:\n{prompt}\n")
    print("-" * 60)

    try:
        result = generate_response(prompt)
        print(f"Ollama response:\n\n{result}\n")
        print("=" * 60)
        print("Smoke test PASSED")
    except OllamaError as exc:
        print(f"\nOllamaError: {exc}")
        print("\nSmoke test FAILED — check that Ollama is running.")
        sys.exit(1)


if __name__ == "__main__":
    main()

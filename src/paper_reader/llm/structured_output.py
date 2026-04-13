"""Structured JSON parsing helpers for LLM responses."""

from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

ModelT = TypeVar("ModelT", bound=BaseModel)


class StructuredOutputError(Exception):
    """Raised when an LLM response cannot be parsed into the target model."""


def parse_json_content(content: str, response_model: type[ModelT]) -> ModelT:
    normalized = _strip_code_fences(content)
    if not normalized:
        raise StructuredOutputError("LLM response content is empty.")

    try:
        payload = json.loads(normalized)
    except json.JSONDecodeError as exc:
        raise StructuredOutputError("LLM response is not valid JSON.") from exc

    try:
        return response_model.model_validate(payload)
    except ValidationError as exc:
        raise StructuredOutputError(
            f"LLM response does not match {response_model.__name__}."
        ) from exc


def _strip_code_fences(content: str) -> str:
    stripped = content.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()
    return stripped

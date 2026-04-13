"""Golden sample loading for prompt evaluation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paper_reader.paths import get_goldens_root


class GoldenSetError(Exception):
    """Base exception for golden set failures."""


class GoldenTaskNotFoundError(GoldenSetError):
    """Raised when a golden task directory is missing."""


class GoldenSetNotFoundError(GoldenSetError):
    """Raised when a named golden set directory is missing."""


class GoldenSampleValidationError(GoldenSetError):
    """Raised when a sample file is invalid."""


@dataclass(frozen=True)
class GoldenSample:
    sample_id: str
    input: dict[str, Any]
    expected: dict[str, Any]
    fixture_outputs: dict[str, dict[str, Any]]
    source_path: Path


def load_golden_set(task: str, golden_set: str) -> list[GoldenSample]:
    task_dir = get_goldens_root() / task
    if not task_dir.exists() or not task_dir.is_dir():
        raise GoldenTaskNotFoundError(f"Golden task not found: {task}")

    golden_dir = task_dir / golden_set
    if not golden_dir.exists() or not golden_dir.is_dir():
        raise GoldenSetNotFoundError(
            f"Golden set not found for task {task}: {golden_set}"
        )

    sample_paths = sorted(
        path for path in golden_dir.iterdir() if path.is_file() and path.suffix.lower() == ".json"
    )

    return [_load_sample(path) for path in sample_paths]


def _load_sample(path: Path) -> GoldenSample:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GoldenSampleValidationError(
            f"Golden sample is not valid JSON: {path}"
        ) from exc

    required_fields = {"sample_id", "input", "expected", "fixture_outputs"}
    missing_fields = sorted(required_fields - set(payload))
    if missing_fields:
        raise GoldenSampleValidationError(
            f"Golden sample missing required fields {missing_fields}: {path}"
        )

    sample_id = payload["sample_id"]
    input_payload = payload["input"]
    expected = payload["expected"]
    fixture_outputs = payload["fixture_outputs"]

    if not isinstance(sample_id, str) or not sample_id.strip():
        raise GoldenSampleValidationError(f"Golden sample has invalid sample_id: {path}")
    if not isinstance(input_payload, dict):
        raise GoldenSampleValidationError(f"Golden sample input must be an object: {path}")
    if not isinstance(expected, dict):
        raise GoldenSampleValidationError(f"Golden sample expected must be an object: {path}")
    if not isinstance(fixture_outputs, dict) or not fixture_outputs:
        raise GoldenSampleValidationError(
            f"Golden sample fixture_outputs must be a non-empty object: {path}"
        )

    required_input_fields = {"paper_id", "context", "source_pages"}
    missing_input_fields = sorted(required_input_fields - set(input_payload))
    if missing_input_fields:
        raise GoldenSampleValidationError(
            f"Golden sample input missing required fields {missing_input_fields}: {path}"
        )

    if not isinstance(input_payload["paper_id"], str) or not input_payload["paper_id"].strip():
        raise GoldenSampleValidationError(
            f"Golden sample input.paper_id must be a non-empty string: {path}"
        )
    if not isinstance(input_payload["context"], str):
        raise GoldenSampleValidationError(
            f"Golden sample input.context must be a string: {path}"
        )
    if not isinstance(input_payload["source_pages"], list) or not all(
        isinstance(page, int) for page in input_payload["source_pages"]
    ):
        raise GoldenSampleValidationError(
            f"Golden sample input.source_pages must be a list of integers: {path}"
        )

    for version, version_payload in fixture_outputs.items():
        if not isinstance(version, str) or not version.strip():
            raise GoldenSampleValidationError(
                f"Golden sample fixture_outputs has an invalid version key: {path}"
            )
        if not isinstance(version_payload, dict):
            raise GoldenSampleValidationError(
                f"Golden sample fixture output for {version} must be an object: {path}"
            )

    return GoldenSample(
        sample_id=sample_id,
        input=input_payload,
        expected=expected,
        fixture_outputs=fixture_outputs,
        source_path=path,
    )

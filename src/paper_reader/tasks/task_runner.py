"""Task dispatcher for CLI entrypoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from paper_reader.tasks.institution_task import InstitutionRunReport, run_institution_task


class TaskRunnerError(Exception):
    """Base exception for task dispatch failures."""


class UnsupportedTaskError(TaskRunnerError):
    """Raised when a task name is not supported."""


def run_task(
    task: str,
    *,
    input_set: str,
    prompt_version: str | None = None,
    output_dir: Path | None = None,
    client: Any | None = None,
) -> InstitutionRunReport:
    if task != "institution":
        raise UnsupportedTaskError(f"Unsupported task: {task}")

    return run_institution_task(
        input_set=input_set,
        prompt_version=prompt_version,
        output_dir=output_dir,
        client=client,
    )

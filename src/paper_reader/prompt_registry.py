"""Prompt bundle discovery and rendering."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined

from paper_reader.paths import get_prompts_root


class PromptRegistryError(Exception):
    """Base exception for prompt registry failures."""


class PromptTaskNotFoundError(PromptRegistryError):
    """Raised when a prompt task is not present."""


class PromptVersionNotFoundError(PromptRegistryError):
    """Raised when a prompt version is not present."""


class PromptTemplateMissingError(PromptRegistryError):
    """Raised when a required template file is missing."""


@dataclass(frozen=True)
class PromptBundle:
    task: str
    version: str
    system_template_path: Path
    user_template_path: Path
    notes_path: Path | None = None


@dataclass(frozen=True)
class RenderedPrompt:
    task: str
    version: str
    sample_id: str
    system_prompt: str
    user_prompt: str


class PromptRegistry:
    """Load file-based prompt bundles by task and version."""

    def __init__(self, prompts_root: Path | None = None) -> None:
        self.prompts_root = prompts_root or get_prompts_root()

    def load(self, task: str, version: str) -> PromptBundle:
        task_dir = self.prompts_root / task
        if not task_dir.exists() or not task_dir.is_dir():
            raise PromptTaskNotFoundError(f"Prompt task not found: {task}")

        version_dir = task_dir / version
        if not version_dir.exists() or not version_dir.is_dir():
            raise PromptVersionNotFoundError(
                f"Prompt version not found for task {task}: {version}"
            )

        system_template_path = version_dir / "system.j2"
        user_template_path = version_dir / "user.j2"
        notes_path = version_dir / "notes.md"

        missing_files = [
            path.name
            for path in (system_template_path, user_template_path)
            if not path.exists() or not path.is_file()
        ]
        if missing_files:
            raise PromptTemplateMissingError(
                f"Missing prompt template(s) for {task}/{version}: {', '.join(missing_files)}"
            )

        return PromptBundle(
            task=task,
            version=version,
            system_template_path=system_template_path,
            user_template_path=user_template_path,
            notes_path=notes_path if notes_path.exists() and notes_path.is_file() else None,
        )

    def list_versions(self, task: str) -> list[str]:
        task_dir = self.prompts_root / task
        if not task_dir.exists() or not task_dir.is_dir():
            raise PromptTaskNotFoundError(f"Prompt task not found: {task}")

        versions = []
        for path in task_dir.iterdir():
            if not path.is_dir():
                continue
            if (path / "system.j2").is_file() and (path / "user.j2").is_file():
                versions.append(path.name)
        return sorted(versions)


def render_prompt(bundle: PromptBundle, sample: Any) -> RenderedPrompt:
    return render_prompt_from_input(
        bundle,
        sample_id=sample.sample_id,
        input_payload=sample.input,
    )


def render_prompt_from_input(
    bundle: PromptBundle,
    *,
    sample_id: str,
    input_payload: dict[str, Any],
) -> RenderedPrompt:
    env = Environment(undefined=StrictUndefined, autoescape=False)
    context = {
        "sample_id": sample_id,
        "input": input_payload,
    }
    system_prompt = env.from_string(
        bundle.system_template_path.read_text(encoding="utf-8")
    ).render(**context)
    user_prompt = env.from_string(
        bundle.user_template_path.read_text(encoding="utf-8")
    ).render(**context)

    return RenderedPrompt(
        task=bundle.task,
        version=bundle.version,
        sample_id=sample_id,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )

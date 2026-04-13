"""Helpers for loading and rendering task prompts."""

from __future__ import annotations

from typing import Any

from paper_reader.prompt_registry import PromptRegistry, RenderedPrompt, render_prompt_from_input


def load_rendered_prompt(
    *,
    task: str,
    version: str,
    sample_id: str,
    input_payload: dict[str, Any],
    registry: PromptRegistry | None = None,
) -> RenderedPrompt:
    active_registry = registry or PromptRegistry()
    bundle = active_registry.load(task, version)
    return render_prompt_from_input(
        bundle,
        sample_id=sample_id,
        input_payload=input_payload,
    )

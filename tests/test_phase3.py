"""Phase 3 tests for prompt registry and evaluation."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import paper_reader.golden_sets as golden_sets_module
from paper_reader.cli import app
from paper_reader.golden_sets import (
    GoldenSampleValidationError,
    load_golden_set,
)
from paper_reader.prompt_eval import PromptEvalError, evaluate_prompt_versions
from paper_reader.prompt_registry import (
    PromptRegistry,
    PromptTaskNotFoundError,
    PromptTemplateMissingError,
    PromptVersionNotFoundError,
    render_prompt,
)

runner = CliRunner()
FIXTURES_ROOT = PROJECT_ROOT / "tests" / "fixtures"


def test_prompt_registry_loads_versions_and_lists_stably() -> None:
    registry = PromptRegistry()

    versions = registry.list_versions("institution")
    bundle = registry.load("institution", "v1")

    assert versions == ["v1", "v2"]
    assert bundle.system_template_path.name == "system.j2"
    assert bundle.user_template_path.name == "user.j2"
    assert bundle.notes_path and bundle.notes_path.name == "notes.md"


def test_prompt_registry_raises_for_missing_task_and_version() -> None:
    registry = PromptRegistry()

    with pytest.raises(PromptTaskNotFoundError):
        registry.list_versions("missing_task")

    with pytest.raises(PromptVersionNotFoundError):
        registry.load("institution", "v999")


def test_prompt_registry_raises_when_required_template_is_missing() -> None:
    registry = PromptRegistry(
        prompts_root=FIXTURES_ROOT / "prompts_missing_template",
    )

    with pytest.raises(PromptTemplateMissingError):
        registry.load("institution", "v1")


def test_load_golden_set_and_render_prompt() -> None:
    samples = load_golden_set("institution", "golden_01")
    registry = PromptRegistry()
    bundle = registry.load("institution", "v2")

    rendered = render_prompt(bundle, samples[0])

    assert len(samples) == 2
    assert "sample_001" in rendered.user_prompt
    assert samples[0].input["paper_id"] in rendered.user_prompt
    assert str(samples[0].input["source_pages"]) in rendered.user_prompt
    assert samples[0].input["context"] in rendered.user_prompt
    assert rendered.system_prompt.strip()


def test_load_golden_set_raises_for_invalid_json(monkeypatch) -> None:
    monkeypatch.setattr(
        golden_sets_module,
        "get_goldens_root",
        lambda: FIXTURES_ROOT / "goldens_invalid_json",
    )

    with pytest.raises(GoldenSampleValidationError):
        load_golden_set("institution", "golden_bad")


def test_load_golden_set_raises_for_missing_required_fields(monkeypatch) -> None:
    monkeypatch.setattr(
        golden_sets_module,
        "get_goldens_root",
        lambda: FIXTURES_ROOT / "goldens_missing_fields",
    )

    with pytest.raises(GoldenSampleValidationError):
        load_golden_set("institution", "golden_bad")


def test_evaluate_prompt_versions_exports_json_and_csv() -> None:
    report = evaluate_prompt_versions(
        task="institution",
        golden_set="golden_01",
        versions=["v1", "v2"],
        runner="fixture",
    )

    assert report.output_dir.exists()
    assert report.results_json_path.exists()
    assert report.summary_csv_path.exists()
    assert [item.version for item in report.summary] == ["v1", "v2"]

    results_payload = json.loads(report.results_json_path.read_text(encoding="utf-8"))
    assert results_payload["task"] == "institution"
    assert results_payload["golden_set"] == "golden_01"
    assert len(results_payload["sample_results"]) == 4
    assert {item["version"] for item in results_payload["sample_results"]} == {"v1", "v2"}

    with report.summary_csv_path.open("r", encoding="utf-8", newline="") as file_obj:
        rows = list(csv.DictReader(file_obj))
    assert len(rows) == 2
    assert {row["version"] for row in rows} == {"v1", "v2"}


def test_fixture_runner_requires_requested_version_in_sample(monkeypatch) -> None:
    monkeypatch.setattr(
        golden_sets_module,
        "get_goldens_root",
        lambda: FIXTURES_ROOT / "goldens_missing_fixture_version",
    )

    with pytest.raises(PromptEvalError):
        evaluate_prompt_versions(
            task="institution",
            golden_set="golden_bad",
            versions=["v2"],
            runner="fixture",
        )


def test_eval_prompts_cli_supports_multiple_versions_and_writes_outputs() -> None:
    result = runner.invoke(
        app,
        [
            "eval-prompts",
            "--task",
            "institution",
            "--golden-set",
            "golden_01",
            "--prompt-version",
            "v1",
            "--prompt-version",
            "v2",
        ],
    )

    assert result.exit_code == 0
    assert "Task: institution" in result.stdout
    assert "Golden set: golden_01" in result.stdout
    assert "Results JSON:" in result.stdout
    assert "- v1:" in result.stdout
    assert "- v2:" in result.stdout


def test_eval_prompts_cli_requires_at_least_one_version() -> None:
    result = runner.invoke(
        app,
        [
            "eval-prompts",
            "--task",
            "institution",
            "--golden-set",
            "golden_01",
        ],
    )

    assert result.exit_code == 1
    assert "At least one --prompt-version must be provided." in result.stderr

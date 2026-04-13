"""Prompt evaluation framework with a fixture-based runner."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from paper_reader.golden_sets import GoldenSample, load_golden_set
from paper_reader.paths import get_evals_output_root
from paper_reader.prompt_registry import (
    PromptBundle,
    PromptRegistry,
    RenderedPrompt,
    render_prompt,
)


class PromptEvalError(Exception):
    """Base exception for prompt evaluation failures."""


class UnsupportedRunnerError(PromptEvalError):
    """Raised when a runner is not supported."""


@dataclass(frozen=True)
class RunnerOutput:
    runner: str
    predicted: dict[str, Any]


@dataclass(frozen=True)
class EvalSampleResult:
    task: str
    golden_set: str
    version: str
    sample_id: str
    exact_match: bool
    matched_fields: int
    total_fields: int
    field_accuracy: float
    mismatched_fields: list[str]
    rendered_prompt: RenderedPrompt
    runner_output: RunnerOutput
    expected: dict[str, Any]

    def to_json_ready(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "golden_set": self.golden_set,
            "version": self.version,
            "sample_id": self.sample_id,
            "exact_match": self.exact_match,
            "matched_fields": self.matched_fields,
            "total_fields": self.total_fields,
            "field_accuracy": self.field_accuracy,
            "mismatched_fields": self.mismatched_fields,
            "rendered_prompt": asdict(self.rendered_prompt),
            "runner_output": asdict(self.runner_output),
            "expected": self.expected,
        }


@dataclass(frozen=True)
class EvalVersionSummary:
    task: str
    golden_set: str
    version: str
    sample_count: int
    exact_match_count: int
    avg_field_accuracy: float


@dataclass(frozen=True)
class EvalReport:
    task: str
    golden_set: str
    runner: str
    versions: list[str]
    sample_results: list[EvalSampleResult]
    summary: list[EvalVersionSummary]
    output_dir: Path
    results_json_path: Path
    summary_csv_path: Path


class PromptEvalRunner:
    """Runner interface for prompt evaluation backends."""

    name = "base"

    def run(self, rendered_prompt: RenderedPrompt, sample: GoldenSample) -> RunnerOutput:
        raise NotImplementedError


class FixtureRunner(PromptEvalRunner):
    """Return canned outputs stored in the golden sample."""

    name = "fixture"

    def run(self, rendered_prompt: RenderedPrompt, sample: GoldenSample) -> RunnerOutput:
        try:
            predicted = sample.fixture_outputs[rendered_prompt.version]
        except KeyError as exc:
            raise PromptEvalError(
                f"Golden sample {sample.sample_id} is missing fixture output for version {rendered_prompt.version}."
            ) from exc
        return RunnerOutput(runner=self.name, predicted=predicted)


def evaluate_prompt_versions(
    task: str,
    golden_set: str,
    versions: list[str],
    runner: str = "fixture",
) -> EvalReport:
    unique_versions = list(dict.fromkeys(versions))
    if not unique_versions:
        raise PromptEvalError("At least one prompt version must be provided.")

    registry = PromptRegistry()
    prompt_bundles = [registry.load(task, version) for version in unique_versions]
    samples = load_golden_set(task, golden_set)
    selected_runner = _get_runner(runner)

    sample_results: list[EvalSampleResult] = []
    for bundle in prompt_bundles:
        for sample in samples:
            rendered = render_prompt(bundle, sample)
            runner_output = selected_runner.run(rendered, sample)
            score = score_institution_prediction(
                predicted=runner_output.predicted,
                expected=sample.expected,
            )
            sample_results.append(
                EvalSampleResult(
                    task=task,
                    golden_set=golden_set,
                    version=bundle.version,
                    sample_id=sample.sample_id,
                    exact_match=score["exact_match"],
                    matched_fields=score["matched_fields"],
                    total_fields=score["total_fields"],
                    field_accuracy=score["field_accuracy"],
                    mismatched_fields=score["mismatched_fields"],
                    rendered_prompt=rendered,
                    runner_output=runner_output,
                    expected=sample.expected,
                )
            )

    summary = _build_summary(task, golden_set, unique_versions, sample_results)
    output_dir = _create_output_dir(task, golden_set)
    results_json_path = output_dir / "results.json"
    summary_csv_path = output_dir / "summary.csv"
    _write_results_json(results_json_path, task, golden_set, selected_runner.name, unique_versions, sample_results, summary)
    _write_summary_csv(summary_csv_path, summary)

    return EvalReport(
        task=task,
        golden_set=golden_set,
        runner=selected_runner.name,
        versions=unique_versions,
        sample_results=sample_results,
        summary=summary,
        output_dir=output_dir,
        results_json_path=results_json_path,
        summary_csv_path=summary_csv_path,
    )


def score_institution_prediction(
    *,
    predicted: dict[str, Any],
    expected: dict[str, Any],
) -> dict[str, Any]:
    field_names = sorted(expected.keys())
    total_fields = len(field_names)
    matched_fields = 0
    mismatched_fields: list[str] = []

    for field_name in field_names:
        if predicted.get(field_name) == expected.get(field_name):
            matched_fields += 1
        else:
            mismatched_fields.append(field_name)

    exact_match = matched_fields == total_fields
    field_accuracy = 1.0 if total_fields == 0 else matched_fields / total_fields
    return {
        "exact_match": exact_match,
        "matched_fields": matched_fields,
        "total_fields": total_fields,
        "field_accuracy": field_accuracy,
        "mismatched_fields": mismatched_fields,
    }


def _get_runner(runner_name: str) -> PromptEvalRunner:
    if runner_name != "fixture":
        raise UnsupportedRunnerError(f"Unsupported eval runner: {runner_name}")
    return FixtureRunner()


def _build_summary(
    task: str,
    golden_set: str,
    versions: list[str],
    sample_results: list[EvalSampleResult],
) -> list[EvalVersionSummary]:
    summaries: list[EvalVersionSummary] = []
    for version in versions:
        version_results = [result for result in sample_results if result.version == version]
        sample_count = len(version_results)
        exact_match_count = sum(1 for result in version_results if result.exact_match)
        avg_field_accuracy = (
            0.0
            if not version_results
            else sum(result.field_accuracy for result in version_results) / sample_count
        )
        summaries.append(
            EvalVersionSummary(
                task=task,
                golden_set=golden_set,
                version=version,
                sample_count=sample_count,
                exact_match_count=exact_match_count,
                avg_field_accuracy=avg_field_accuracy,
            )
        )
    return summaries


def _create_output_dir(task: str, golden_set: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_dir = get_evals_output_root() / task / golden_set / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _write_results_json(
    path: Path,
    task: str,
    golden_set: str,
    runner_name: str,
    versions: list[str],
    sample_results: list[EvalSampleResult],
    summary: list[EvalVersionSummary],
) -> None:
    payload = {
        "task": task,
        "golden_set": golden_set,
        "runner": runner_name,
        "versions": versions,
        "sample_results": [result.to_json_ready() for result in sample_results],
        "summary": [asdict(item) for item in summary],
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_summary_csv(path: Path, summary: list[EvalVersionSummary]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file_obj:
        writer = csv.DictWriter(
            file_obj,
            fieldnames=[
                "task",
                "golden_set",
                "version",
                "sample_count",
                "exact_match_count",
                "avg_field_accuracy",
            ],
        )
        writer.writeheader()
        for item in summary:
            writer.writerow(asdict(item))

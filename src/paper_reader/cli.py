"""CLI entrypoints for paper_reader."""

from __future__ import annotations

import json
from enum import Enum
from typing import Annotated, Optional

import typer

from paper_reader.config import get_dotenv_path, get_settings, mask_secret
from paper_reader.input_sets import (
    InputSetError,
    InputSetNotFoundError,
    NoPdfFilesError,
    PaperNotFoundError,
    resolve_paper,
    scan_input_set,
)
from paper_reader.golden_sets import GoldenSetError
from paper_reader.llm.deepseek_client import DeepSeekClientError
from paper_reader.pdf_extract import (
    ExtractionMode,
    PageNotFoundError,
    PdfExtractionError,
    extract_first_page_with_fallback,
    extract_pages,
)
from paper_reader.prompt_eval import PromptEvalError, UnsupportedRunnerError, evaluate_prompt_versions
from paper_reader.prompt_registry import PromptRegistryError
from paper_reader.tasks.institution_task import InstitutionTaskError
from paper_reader.tasks.task_runner import TaskRunnerError, UnsupportedTaskError, run_task

app = typer.Typer(
    no_args_is_help=True,
    help="CLI utilities for the paper_reader project.",
)


class FallbackStrategy(str, Enum):
    FIRST_TWO = "first-two"


class EvalRunner(str, Enum):
    FIXTURE = "fixture"


@app.callback()
def callback() -> None:
    """paper_reader CLI."""


@app.command("config")
def config_command() -> None:
    """Show the active configuration loaded from .env and the process environment."""
    settings = get_settings()
    dotenv_path = get_dotenv_path()

    typer.echo("paper_reader configuration")
    typer.echo(f".env found: {'yes' if dotenv_path else 'no'}")
    typer.echo(f".env path: {dotenv_path if dotenv_path else '<not found>'}")
    typer.echo(f"DEEPSEEK_BASE_URL: {settings.deepseek_base_url}")
    typer.echo(f"DEFAULT_MODEL: {settings.default_model}")
    typer.echo(f"DEEPSEEK_API_KEY set: {'yes' if settings.deepseek_api_key else 'no'}")
    typer.echo(f"DEEPSEEK_API_KEY masked: {mask_secret(settings.deepseek_api_key)}")


@app.command("inspect")
def inspect_command(
    input_set: Annotated[str, typer.Option("--input-set", help="Input set name under input/.")],
) -> None:
    """Scan input/<set_name> and list discovered PDF files."""
    try:
        papers = scan_input_set(input_set)
    except InputSetNotFoundError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    if not papers:
        typer.echo(f"No PDF files found in input/{input_set}.", err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Found {len(papers)} PDF file(s) in input/{input_set}:")
    for paper in papers:
        typer.echo(paper.relative_path.as_posix())


@app.command("extract-pages")
def extract_pages_command(
    input_set: Annotated[str, typer.Option("--input-set", help="Input set name under input/.")],
    paper: Annotated[str, typer.Option("--paper", help="Relative PDF path inside the input set.")],
    mode: Annotated[ExtractionMode, typer.Option("--mode", help="Extraction mode.")],
    pages: Annotated[
        Optional[list[int]],
        typer.Option("--pages", help="0-based page indices. Repeat the option for multiple pages."),
    ] = None,
    fallback: Annotated[
        Optional[FallbackStrategy],
        typer.Option("--fallback", help="Fallback strategy when direct pages are not specified."),
    ] = None,
) -> None:
    """Extract direct pages or use a configured fallback strategy."""
    if bool(pages) == bool(fallback):
        typer.echo("Provide exactly one of --pages or --fallback.", err=True)
        raise typer.Exit(code=1)

    try:
        discovered_paper = resolve_paper(input_set, paper)
        if pages:
            results = extract_pages(discovered_paper, pages, mode)
            _emit_direct_extraction(results)
            return

        if fallback != FallbackStrategy.FIRST_TWO:
            typer.echo(f"Unsupported fallback strategy: {fallback}", err=True)
            raise typer.Exit(code=1)

        result = extract_first_page_with_fallback(discovered_paper, mode)
        _emit_selected_extraction(result)
    except (InputSetNotFoundError, NoPdfFilesError, PaperNotFoundError, PageNotFoundError, PdfExtractionError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


@app.command("eval-prompts")
def eval_prompts_command(
    task: Annotated[str, typer.Option("--task", help="Task name, e.g. institution.")],
    golden_set: Annotated[str, typer.Option("--golden-set", help="Golden set name for the task.")],
    prompt_versions: Annotated[
        Optional[list[str]],
        typer.Option("--prompt-version", help="Prompt version to evaluate. Repeat for comparisons."),
    ] = None,
    runner: Annotated[EvalRunner, typer.Option("--runner", help="Evaluation runner backend.")] = EvalRunner.FIXTURE,
) -> None:
    """Evaluate one or more prompt versions against a golden sample set."""
    if not prompt_versions:
        typer.echo("At least one --prompt-version must be provided.", err=True)
        raise typer.Exit(code=1)

    try:
        report = evaluate_prompt_versions(
            task=task,
            golden_set=golden_set,
            versions=prompt_versions,
            runner=runner.value,
        )
    except (PromptRegistryError, GoldenSetError, PromptEvalError, UnsupportedRunnerError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Task: {report.task}")
    typer.echo(f"Golden set: {report.golden_set}")
    typer.echo(f"Runner: {report.runner}")
    typer.echo(f"Output directory: {report.output_dir}")
    typer.echo(f"Results JSON: {report.results_json_path}")
    typer.echo(f"Summary CSV: {report.summary_csv_path}")
    typer.echo("Version summary:")
    for item in report.summary:
        typer.echo(
            f"- {item.version}: samples={item.sample_count}, "
            f"exact_match={item.exact_match_count}, "
            f"avg_field_accuracy={item.avg_field_accuracy:.3f}"
        )


@app.command("run-task")
def run_task_command(
    task: Annotated[str, typer.Argument(help="Task name to run.")],
    input_set: Annotated[str, typer.Option("--input-set", help="Input set name under input/.")],
    prompt_version: Annotated[
        Optional[str],
        typer.Option("--prompt-version", help="Override the task default prompt version."),
    ] = None,
) -> None:
    """Run a task pipeline against an input set."""
    try:
        report = run_task(
            task,
            input_set=input_set,
            prompt_version=prompt_version,
        )
    except (
        InputSetError,
        TaskRunnerError,
        UnsupportedTaskError,
        InstitutionTaskError,
        DeepSeekClientError,
        PromptRegistryError,
    ) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Task: {report.task}")
    typer.echo(f"Input set: {report.input_set}")
    typer.echo(f"Prompt version: {report.prompt_version}")
    typer.echo(f"Output directory: {report.output_dir}")
    typer.echo(f"Workbook: {report.xlsx_path}")
    typer.echo(f"JSON directory: {report.json_dir}")
    typer.echo(f"Review queue: {report.review_queue_path}")
    typer.echo(f"Run state: {report.run_state_path}")
    typer.echo(
        "Summary: "
        f"processed={report.processed_count}, "
        f"ok={report.ok_count}, "
        f"needs_review={report.needs_review_count}, "
        f"error={report.error_count}"
    )


def main() -> None:
    app()


def _emit_direct_extraction(results) -> None:
    if not results:
        return

    first = results[0]
    if first.mode == ExtractionMode.TEXT:
        if len(results) == 1:
            typer.echo(first.text or "", nl=False)
            return

        for index, result in enumerate(results):
            if index:
                typer.echo()
            typer.echo(f"=== page {result.page_index} ===")
            typer.echo(result.text or "", nl=False)
        return

    payload = [result.to_content_payload() for result in results]
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _emit_selected_extraction(result) -> None:
    if result.mode == ExtractionMode.TEXT:
        typer.echo(result.text or "", nl=False)
        return

    typer.echo(json.dumps(result.to_content_payload(), ensure_ascii=False, indent=2))

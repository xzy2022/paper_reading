"""Phase 4 tests for the institution task pipeline."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import fitz
from openpyxl import load_workbook
from typer.testing import CliRunner

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
INPUT_ROOT = PROJECT_ROOT / "input"
OUTPUT_ROOT = PROJECT_ROOT / "output"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import paper_reader.cli as cli_module
import paper_reader.tasks.institution_task as institution_task_module
from paper_reader.llm.deepseek_client import DeepSeekClient, DeepSeekResponseError
from paper_reader.tasks.institution_task import (
    InstitutionExtraction,
    InstitutionRunReport,
    load_notable_experts,
    load_notable_labs,
    match_notable_expert,
    match_notable_lab,
    normalize_institution,
    run_institution_task,
)

runner = CliRunner()


def make_pdf(path: Path, page_texts: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    try:
        for text in page_texts:
            page = document.new_page()
            if text:
                page.insert_text((72, 72), text)
        document.save(path)
    finally:
        document.close()


def unique_token(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


class FakeInstitutionClient:
    def __init__(self, responses: list[InstitutionExtraction | dict[str, object] | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, str]] = []

    def generate_json(self, *, system_prompt: str, user_prompt: str, response_model):
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        if not self._responses:
            raise AssertionError("No fake responses left for generate_json().")
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, InstitutionExtraction):
            return response
        return response_model.model_validate(response)


def make_openai_stub(content: str):
    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    return SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))


def test_deepseek_client_generate_json_parses_valid_response() -> None:
    payload = json.dumps(
        {
            "paper_title": "Paper",
            "author_names": ["Alice"],
            "institution_candidates": ["ANU"],
            "primary_institution_raw": "ANU",
            "primary_institution_reason": "Author affiliation line",
            "corresponding_author": "Alice",
            "confidence": "high",
            "evidence_pages": [1],
            "evidence_quotes": ["ANU"],
            "notes": "",
        }
    )
    client = DeepSeekClient(client=make_openai_stub(payload))

    result = client.generate_json(
        system_prompt="system",
        user_prompt="user",
        response_model=InstitutionExtraction,
    )

    assert result.primary_institution_raw == "ANU"
    assert result.confidence == "high"


def test_deepseek_client_raises_for_invalid_json() -> None:
    client = DeepSeekClient(client=make_openai_stub("not json"))

    try:
        client.generate_json(
            system_prompt="system",
            user_prompt="user",
            response_model=InstitutionExtraction,
        )
    except DeepSeekResponseError as exc:
        assert "valid JSON" in str(exc)
    else:
        raise AssertionError("DeepSeekResponseError was not raised for invalid JSON.")


def test_normalization_and_notable_matching_use_knowledge_files() -> None:
    assert normalize_institution("QUT") == "Queensland University of Technology"

    lab_match = match_notable_lab(
        "Australian National University",
        "This work comes from the Australian Centre for Robotic Vision.",
        load_notable_labs(),
    )
    expert_match = match_notable_expert(
        "Stephen Gould",
        ["Stephen Gould", "Anton van den Hengel"],
        load_notable_experts(),
    )

    assert lab_match is not None
    assert lab_match.value == "Australian Centre for Robotic Vision"
    assert expert_match is not None
    assert expert_match.value == "Stephen Gould"


def test_run_institution_task_uses_first_page_only_when_confident() -> None:
    set_name = unique_token("phase4-first")
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    output_dir = OUTPUT_ROOT / unique_token("phase4-output-first")
    make_pdf(
        paper_path,
        [
            "Vision-and-Language Navigation\nPeter Anderson\nAustralian National University\npeter@anu.edu.au",
            "Second page text",
        ],
    )
    client = FakeInstitutionClient(
        [
            {
                "paper_title": "Vision-and-Language Navigation",
                "author_names": ["Peter Anderson"],
                "institution_candidates": ["Australian National University"],
                "primary_institution_raw": "Australian National University",
                "primary_institution_reason": "The only institution on the title page.",
                "corresponding_author": "Peter Anderson",
                "confidence": "high",
                "evidence_pages": [1],
                "evidence_quotes": ["Australian National University"],
                "notes": "",
            }
        ]
    )

    report = run_institution_task(
        input_set=set_name,
        output_dir=output_dir,
        client=client,
    )

    assert report.xlsx_path.exists()
    assert report.ok_count == 1
    assert report.needs_review_count == 0
    assert len(client.calls) == 1

    sidecar_path = report.json_dir / "paper.institution.json"
    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert len(payload["attempts"]) == 1
    assert payload["record"]["review_status"] == "ok"

    workbook = load_workbook(report.xlsx_path)
    worksheet = workbook.active
    assert worksheet["C2"].value == "Australian National University"
    assert worksheet["J2"].value == "high"
    assert worksheet["K2"].value == "1"
    assert worksheet["L2"].value == "ok"
    assert not report.review_queue_path.exists()

    run_state_lines = report.run_state_path.read_text(encoding="utf-8").splitlines()
    assert any('"status": "done"' in line for line in run_state_lines)


def test_run_institution_task_falls_back_and_writes_review_queue() -> None:
    set_name = unique_token("phase4-fallback")
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    output_dir = OUTPUT_ROOT / unique_token("phase4-output-fallback")
    make_pdf(
        paper_path,
        [
            "Paper Title\nAuthor A\nInstitution A",
            "Paper Title\nAuthor A\nInstitution A and Institution B",
        ],
    )
    client = FakeInstitutionClient(
        [
            {
                "paper_title": "Paper Title",
                "author_names": ["Author A"],
                "institution_candidates": ["Institution A"],
                "primary_institution_raw": "",
                "primary_institution_reason": "",
                "corresponding_author": "",
                "confidence": "low",
                "evidence_pages": [],
                "evidence_quotes": [],
                "notes": "Need more context.",
            },
            {
                "paper_title": "Paper Title",
                "author_names": ["Author A"],
                "institution_candidates": ["Institution A", "Institution B"],
                "primary_institution_raw": "",
                "primary_institution_reason": "",
                "corresponding_author": "",
                "confidence": "low",
                "evidence_pages": [1, 2],
                "evidence_quotes": ["Institution A and Institution B"],
                "notes": "Still ambiguous.",
            },
        ]
    )

    report = run_institution_task(
        input_set=set_name,
        output_dir=output_dir,
        client=client,
    )

    assert len(client.calls) == 2
    assert report.needs_review_count == 1
    assert report.error_count == 0
    assert report.review_queue_path.exists()

    review_lines = report.review_queue_path.read_text(encoding="utf-8").splitlines()
    assert len(review_lines) == 1
    assert '"review_status": "needs_review"' in review_lines[0]

    workbook = load_workbook(report.xlsx_path)
    worksheet = workbook.active
    assert worksheet["C2"].value is None
    assert worksheet["L2"].value == "needs_review"


def test_run_institution_task_marks_error_when_fallback_call_fails() -> None:
    set_name = unique_token("phase4-error")
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    output_dir = OUTPUT_ROOT / unique_token("phase4-output-error")
    make_pdf(
        paper_path,
        [
            "Paper Title\nAuthor A\nInstitution A",
            "Paper Title\nAuthor A\nInstitution A and Institution B",
        ],
    )
    client = FakeInstitutionClient(
        [
            {
                "paper_title": "Paper Title",
                "author_names": ["Author A"],
                "institution_candidates": ["Institution A"],
                "primary_institution_raw": "",
                "primary_institution_reason": "",
                "corresponding_author": "",
                "confidence": "low",
                "evidence_pages": [],
                "evidence_quotes": [],
                "notes": "",
            },
            DeepSeekResponseError("LLM response is not valid JSON."),
        ]
    )

    report = run_institution_task(
        input_set=set_name,
        output_dir=output_dir,
        client=client,
    )

    assert report.error_count == 1
    assert report.review_queue_path.exists()
    assert '"review_status": "error"' in report.review_queue_path.read_text(encoding="utf-8")

    sidecar_path = report.json_dir / "paper.institution.json"
    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert payload["record"]["review_status"] == "error"
    assert "valid JSON" in payload["record"]["notes"]


def test_run_task_cli_reports_summary(monkeypatch) -> None:
    fake_report = InstitutionRunReport(
        task="institution",
        input_set="01_vln_base",
        prompt_version="v1",
        output_dir=PROJECT_ROOT / "output" / "runs" / "fake",
        xlsx_path=PROJECT_ROOT / "output" / "runs" / "fake" / "institutions.xlsx",
        json_dir=PROJECT_ROOT / "output" / "runs" / "fake" / "json",
        review_queue_path=PROJECT_ROOT / "output" / "runs" / "fake" / "review_queue.jsonl",
        run_state_path=PROJECT_ROOT / "output" / "runs" / "fake" / "logs" / "run_state.jsonl",
        processed_count=6,
        ok_count=4,
        needs_review_count=1,
        error_count=1,
    )
    monkeypatch.setattr(cli_module, "run_task", lambda *args, **kwargs: fake_report)

    result = runner.invoke(
        cli_module.app,
        [
            "run-task",
            "institution",
            "--input-set",
            "01_vln_base",
        ],
    )

    assert result.exit_code == 0
    assert "Task: institution" in result.stdout
    assert "Workbook:" in result.stdout
    assert "processed=6" in result.stdout

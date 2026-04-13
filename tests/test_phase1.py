"""Phase 1 tests for input scanning and PDF extraction."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import fitz
import pytest
from typer.testing import CliRunner

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
INPUT_ROOT = PROJECT_ROOT / "input"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from paper_reader.cli import app
from paper_reader.input_sets import InputSetNotFoundError, resolve_paper, scan_input_set
from paper_reader.pdf_extract import (
    ExtractionMode,
    PageNotFoundError,
    PdfExtractionError,
    _extract_page_content_from_page,
    extract_first_page_with_fallback,
    extract_pages,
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


def test_scan_input_set_lists_pdfs_in_stable_order() -> None:
    set_name = "phase1_scan_suite"
    base_dir = INPUT_ROOT / set_name
    make_pdf(base_dir / "b_second.pdf", ["second"])
    make_pdf(base_dir / "nested" / "a_first.pdf", ["first"])

    papers = scan_input_set(set_name)

    assert [paper.relative_path.as_posix() for paper in papers] == [
        "b_second.pdf",
        "nested/a_first.pdf",
    ]


def test_scan_input_set_raises_for_missing_directory() -> None:
    with pytest.raises(InputSetNotFoundError):
        scan_input_set(unique_token("missing"))


def test_extract_pages_text_mode_and_cache() -> None:
    set_name = "phase1_extract_text"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    token = unique_token("text")
    make_pdf(paper_path, [f"Page zero {token}", f"Page one {token}"])

    paper = resolve_paper(set_name, "paper.pdf")

    first_result = extract_pages(paper, [0, 1], ExtractionMode.TEXT)
    second_result = extract_pages(paper, [0, 1], ExtractionMode.TEXT)

    assert [result.page_index for result in first_result] == [0, 1]
    assert first_result[0].text and token in first_result[0].text
    assert first_result[0].cache_hit is False
    assert second_result[0].cache_hit is True
    assert second_result[0].text == first_result[0].text
    assert second_result[1].cache_hit is True


def test_extract_pages_blocks_mode_normalizes_payload() -> None:
    set_name = "phase1_extract_blocks"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    token = unique_token("blocks")
    make_pdf(paper_path, [f"Block payload {token}"])

    paper = resolve_paper(set_name, "paper.pdf")
    result = extract_pages(paper, [0], ExtractionMode.BLOCKS)[0]

    assert result.mode == ExtractionMode.BLOCKS
    assert result.blocks
    first_block = result.blocks[0]
    assert set(first_block) == {"bbox", "text", "block_no", "block_type"}
    assert token in first_block["text"]


def test_extract_first_page_with_fallback_prefers_page_zero_when_non_empty() -> None:
    set_name = "phase1_fallback_first"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    token = unique_token("first")
    make_pdf(paper_path, [f"Primary page {token}", f"Fallback page {token}"])

    paper = resolve_paper(set_name, "paper.pdf")
    result = extract_first_page_with_fallback(paper, ExtractionMode.TEXT)

    assert result.selected_page_index == 0
    assert result.fallback_used is False
    assert result.text and token in result.text


def test_extract_first_page_with_fallback_uses_page_one_when_page_zero_empty() -> None:
    set_name = "phase1_fallback_second"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    token = unique_token("second")
    make_pdf(paper_path, ["", f"Recovered from second page {token}"])

    paper = resolve_paper(set_name, "paper.pdf")
    result = extract_first_page_with_fallback(paper, ExtractionMode.TEXT)

    assert result.selected_page_index == 1
    assert result.fallback_used is True
    assert result.text and token in result.text


def test_extract_first_page_with_fallback_fails_when_both_pages_are_empty() -> None:
    set_name = "phase1_fallback_empty"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    make_pdf(paper_path, ["", ""])

    paper = resolve_paper(set_name, "paper.pdf")

    with pytest.raises(PdfExtractionError):
        extract_first_page_with_fallback(paper, ExtractionMode.TEXT)


def test_extract_pages_raises_for_missing_page_index() -> None:
    set_name = "phase1_missing_page"
    paper_path = INPUT_ROOT / set_name / "paper.pdf"
    make_pdf(paper_path, ["Only one page"])

    paper = resolve_paper(set_name, "paper.pdf")

    with pytest.raises(PageNotFoundError):
        extract_pages(paper, [1], ExtractionMode.TEXT)


def test_extract_page_content_from_page_uses_sort_true_for_text_and_blocks() -> None:
    class FakePage:
        def __init__(self) -> None:
            self.calls: list[tuple[str, bool]] = []

        def get_text(self, mode: str, *, sort: bool):
            self.calls.append((mode, sort))
            if mode == "text":
                return "fake text"
            return [(0, 0, 10, 10, "fake block", 0, 0)]

    text_page = FakePage()
    blocks_page = FakePage()

    text_payload = _extract_page_content_from_page(text_page, ExtractionMode.TEXT)
    blocks_payload = _extract_page_content_from_page(blocks_page, ExtractionMode.BLOCKS)

    assert text_page.calls == [("text", True)]
    assert blocks_page.calls == [("blocks", True)]
    assert text_payload == "fake text"
    assert blocks_payload == [
        {"bbox": [0.0, 0.0, 10.0, 10.0], "text": "fake block", "block_no": 0, "block_type": 0}
    ]


def test_inspect_command_lists_discovered_pdfs() -> None:
    set_name = "phase1_cli_inspect"
    make_pdf(INPUT_ROOT / set_name / "one.pdf", ["one"])
    make_pdf(INPUT_ROOT / set_name / "nested" / "two.pdf", ["two"])

    result = runner.invoke(app, ["inspect", "--input-set", set_name])

    assert result.exit_code == 0
    assert f"Found 2 PDF file(s) in input/{set_name}:" in result.stdout
    assert "nested/two.pdf" in result.stdout


def test_inspect_command_fails_for_empty_input_set() -> None:
    set_name = "phase1_cli_empty"
    (INPUT_ROOT / set_name).mkdir(parents=True, exist_ok=True)

    result = runner.invoke(app, ["inspect", "--input-set", set_name])

    assert result.exit_code == 1
    assert f"No PDF files found in input/{set_name}." in result.stderr


def test_extract_pages_command_outputs_text() -> None:
    set_name = "phase1_cli_extract_text"
    token = unique_token("cli-text")
    make_pdf(INPUT_ROOT / set_name / "paper.pdf", [f"CLI page {token}", "Other page"])

    result = runner.invoke(
        app,
        [
            "extract-pages",
            "--input-set",
            set_name,
            "--paper",
            "paper.pdf",
            "--pages",
            "0",
            "--mode",
            "text",
        ],
    )

    assert result.exit_code == 0
    assert token in result.stdout


def test_extract_pages_command_outputs_blocks_json_for_fallback() -> None:
    set_name = "phase1_cli_extract_blocks"
    token = unique_token("cli-blocks")
    make_pdf(INPUT_ROOT / set_name / "paper.pdf", ["", f"CLI blocks {token}"])

    result = runner.invoke(
        app,
        [
            "extract-pages",
            "--input-set",
            set_name,
            "--paper",
            "paper.pdf",
            "--fallback",
            "first-two",
            "--mode",
            "blocks",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert isinstance(payload, list)
    assert any(token in block["text"] for block in payload)

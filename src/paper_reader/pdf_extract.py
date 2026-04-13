"""PyMuPDF-backed page extraction with page-level cache."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable

import fitz

from paper_reader.input_sets import DiscoveredPaper
from paper_reader.text_cache import compute_file_sha256, load_page_cache, write_page_cache


class ExtractionMode(str, Enum):
    TEXT = "text"
    BLOCKS = "blocks"


class PdfExtractionError(Exception):
    """Base exception for PDF extraction failures."""


class PageNotFoundError(PdfExtractionError):
    """Raised when a requested page does not exist."""


@dataclass(frozen=True)
class PageExtraction:
    page_index: int
    mode: ExtractionMode
    cache_hit: bool
    text: str | None = None
    blocks: list[dict[str, Any]] | None = None

    def is_empty(self) -> bool:
        if self.mode == ExtractionMode.TEXT:
            return not (self.text or "").strip()

        if not self.blocks:
            return True

        return not "".join(block["text"] for block in self.blocks).strip()

    def to_content_payload(self) -> Any:
        return self.text if self.mode == ExtractionMode.TEXT else self.blocks


@dataclass(frozen=True)
class SelectedPageExtraction:
    selected_page_index: int
    fallback_used: bool
    cache_hit: bool
    mode: ExtractionMode
    text: str | None = None
    blocks: list[dict[str, Any]] | None = None

    def to_content_payload(self) -> Any:
        return self.text if self.mode == ExtractionMode.TEXT else self.blocks


def extract_pages(
    paper: DiscoveredPaper,
    page_indices: Iterable[int],
    mode: ExtractionMode | str,
) -> list[PageExtraction]:
    normalized_mode = ExtractionMode(mode)
    normalized_indices = list(page_indices)
    if not normalized_indices:
        raise PdfExtractionError("At least one page index must be provided.")

    invalid_indices = [index for index in normalized_indices if index < 0]
    if invalid_indices:
        raise PdfExtractionError(
            f"Page indices must be >= 0, got: {invalid_indices}"
        )

    paper_hash = compute_file_sha256(paper.absolute_path)
    results: dict[int, PageExtraction] = {}
    missing_indices: list[int] = []

    for page_index in normalized_indices:
        cached_payload = load_page_cache(
            paper_hash=paper_hash,
            mode=normalized_mode.value,
            page_index=page_index,
        )
        if cached_payload is None:
            missing_indices.append(page_index)
            continue

        results[page_index] = _payload_to_page_extraction(
            payload=cached_payload,
            cache_hit=True,
        )

    if missing_indices:
        with fitz.open(paper.absolute_path) as document:
            for page_index in missing_indices:
                if page_index >= document.page_count:
                    raise PageNotFoundError(
                        f"Page index {page_index} does not exist in {paper.relative_path.as_posix()}."
                    )

                page = document.load_page(page_index)
                extraction = _extract_page(page, page_index, normalized_mode)
                write_page_cache(
                    paper_hash=paper_hash,
                    mode=normalized_mode.value,
                    page_index=page_index,
                    payload=_page_extraction_to_payload(extraction),
                )
                results[page_index] = extraction

    return [results[page_index] for page_index in normalized_indices]


def extract_first_page_with_fallback(
    paper: DiscoveredPaper,
    mode: ExtractionMode | str,
) -> SelectedPageExtraction:
    normalized_mode = ExtractionMode(mode)
    first_page_result: PageExtraction | None = None

    try:
        first_page_result = extract_pages(paper, [0], normalized_mode)[0]
    except PageNotFoundError:
        first_page_result = None

    if first_page_result is not None and not first_page_result.is_empty():
        return _selected_from_page(first_page_result, fallback_used=False)

    try:
        second_page_result = extract_pages(paper, [1], normalized_mode)[0]
    except PageNotFoundError as exc:
        if first_page_result is None:
            raise PageNotFoundError(
                f"Neither page 0 nor page 1 exists in {paper.relative_path.as_posix()}."
            ) from exc

        raise PageNotFoundError(
            f"Page 0 in {paper.relative_path.as_posix()} is empty and page 1 is unavailable."
        ) from exc

    if second_page_result.is_empty():
        raise PdfExtractionError(
            f"Both page 0 and page 1 are empty in {paper.relative_path.as_posix()}."
        )

    return _selected_from_page(second_page_result, fallback_used=True)


def _extract_page(
    page: fitz.Page,
    page_index: int,
    mode: ExtractionMode,
) -> PageExtraction:
    payload = _extract_page_content_from_page(page, mode)
    if mode == ExtractionMode.TEXT:
        return PageExtraction(
            page_index=page_index,
            mode=mode,
            cache_hit=False,
            text=payload,
        )

    return PageExtraction(
        page_index=page_index,
        mode=mode,
        cache_hit=False,
        blocks=payload,
    )


def _extract_page_content_from_page(
    page: Any,
    mode: ExtractionMode,
) -> str | list[dict[str, Any]]:
    if mode == ExtractionMode.TEXT:
        return page.get_text("text", sort=True)

    raw_blocks = page.get_text("blocks", sort=True)
    return _normalize_blocks(raw_blocks)


def _normalize_blocks(raw_blocks: Iterable[tuple[Any, ...]]) -> list[dict[str, Any]]:
    normalized_blocks: list[dict[str, Any]] = []
    for raw_block in raw_blocks:
        if len(raw_block) < 7:
            continue

        x0, y0, x1, y1, text, block_no, block_type = raw_block[:7]
        normalized_blocks.append(
            {
                "bbox": [float(x0), float(y0), float(x1), float(y1)],
                "text": text or "",
                "block_no": int(block_no),
                "block_type": int(block_type),
            }
        )
    return normalized_blocks


def _page_extraction_to_payload(extraction: PageExtraction) -> dict[str, Any]:
    return {
        "page_index": extraction.page_index,
        "mode": extraction.mode.value,
        "text": extraction.text,
        "blocks": extraction.blocks,
    }


def _payload_to_page_extraction(
    *,
    payload: dict[str, Any],
    cache_hit: bool,
) -> PageExtraction:
    return PageExtraction(
        page_index=int(payload["page_index"]),
        mode=ExtractionMode(payload["mode"]),
        cache_hit=cache_hit,
        text=payload.get("text"),
        blocks=payload.get("blocks"),
    )


def _selected_from_page(
    extraction: PageExtraction,
    *,
    fallback_used: bool,
) -> SelectedPageExtraction:
    return SelectedPageExtraction(
        selected_page_index=extraction.page_index,
        fallback_used=fallback_used,
        cache_hit=extraction.cache_hit,
        mode=extraction.mode,
        text=extraction.text,
        blocks=extraction.blocks,
    )

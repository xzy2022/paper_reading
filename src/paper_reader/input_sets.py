"""Input set discovery helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from paper_reader.paths import get_input_root


class InputSetError(Exception):
    """Base exception for input set errors."""


class InputSetNotFoundError(InputSetError):
    """Raised when the requested input set does not exist."""


class NoPdfFilesError(InputSetError):
    """Raised when an input set exists but contains no PDF files."""


class PaperNotFoundError(InputSetError):
    """Raised when a requested paper cannot be located."""


@dataclass(frozen=True)
class DiscoveredPaper:
    input_set: str
    relative_path: Path
    absolute_path: Path


def scan_input_set(set_name: str) -> list[DiscoveredPaper]:
    set_dir = _resolve_input_set_dir(set_name)
    pdf_paths = sorted(
        (
            path
            for path in set_dir.rglob("*")
            if path.is_file() and path.suffix.lower() == ".pdf"
        ),
        key=lambda path: path.relative_to(set_dir).as_posix(),
    )

    return [
        DiscoveredPaper(
            input_set=set_name,
            relative_path=path.relative_to(set_dir),
            absolute_path=path.resolve(),
        )
        for path in pdf_paths
    ]


def resolve_paper(set_name: str, paper_path: str) -> DiscoveredPaper:
    set_dir = _resolve_input_set_dir(set_name)
    candidate = (set_dir / paper_path).resolve()

    try:
        relative_path = candidate.relative_to(set_dir.resolve())
    except ValueError as exc:
        raise PaperNotFoundError(
            f"Paper path must stay within input/{set_name}: {paper_path}"
        ) from exc

    if not candidate.exists() or not candidate.is_file():
        raise PaperNotFoundError(
            f"Paper not found in input/{set_name}: {paper_path}"
        )

    if candidate.suffix.lower() != ".pdf":
        raise PaperNotFoundError(
            f"Paper must be a PDF file: {paper_path}"
        )

    return DiscoveredPaper(
        input_set=set_name,
        relative_path=relative_path,
        absolute_path=candidate,
    )


def require_papers(set_name: str) -> list[DiscoveredPaper]:
    papers = scan_input_set(set_name)
    if not papers:
        raise NoPdfFilesError(f"No PDF files found in input/{set_name}.")
    return papers


def _resolve_input_set_dir(set_name: str) -> Path:
    clean_name = set_name.strip()
    if not clean_name:
        raise InputSetError("Input set name must not be empty.")

    input_root = get_input_root().resolve()
    set_dir = (input_root / clean_name).resolve()

    try:
        set_dir.relative_to(input_root)
    except ValueError as exc:
        raise InputSetError(
            f"Input set name must stay within {input_root}: {set_name}"
        ) from exc

    if not set_dir.exists() or not set_dir.is_dir():
        raise InputSetNotFoundError(
            f"Input set not found: input/{clean_name}"
        )

    return set_dir

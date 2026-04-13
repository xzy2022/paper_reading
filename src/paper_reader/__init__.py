"""paper_reader package."""

from paper_reader.input_sets import DiscoveredPaper, resolve_paper, scan_input_set
from paper_reader.pdf_extract import (
    ExtractionMode,
    PageExtraction,
    SelectedPageExtraction,
    extract_first_page_with_fallback,
    extract_pages,
)

__all__ = [
    "__version__",
    "DiscoveredPaper",
    "ExtractionMode",
    "PageExtraction",
    "SelectedPageExtraction",
    "extract_first_page_with_fallback",
    "extract_pages",
    "resolve_paper",
    "scan_input_set",
]

__version__ = "0.1.0"

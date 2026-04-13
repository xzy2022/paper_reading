"""paper_reader package."""

from paper_reader.golden_sets import GoldenSample, load_golden_set
from paper_reader.input_sets import DiscoveredPaper, resolve_paper, scan_input_set
from paper_reader.pdf_extract import (
    ExtractionMode,
    PageExtraction,
    SelectedPageExtraction,
    extract_first_page_with_fallback,
    extract_pages,
)
from paper_reader.prompt_eval import (
    EvalReport,
    EvalSampleResult,
    RunnerOutput,
    evaluate_prompt_versions,
)
from paper_reader.prompt_registry import (
    PromptBundle,
    PromptRegistry,
    RenderedPrompt,
    render_prompt,
)

__all__ = [
    "__version__",
    "DiscoveredPaper",
    "EvalReport",
    "EvalSampleResult",
    "ExtractionMode",
    "GoldenSample",
    "PageExtraction",
    "PromptBundle",
    "PromptRegistry",
    "RenderedPrompt",
    "RunnerOutput",
    "SelectedPageExtraction",
    "evaluate_prompt_versions",
    "extract_first_page_with_fallback",
    "extract_pages",
    "load_golden_set",
    "render_prompt",
    "resolve_paper",
    "scan_input_set",
]

__version__ = "0.1.0"

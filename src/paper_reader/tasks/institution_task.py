"""Institution task pipeline."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from paper_reader.input_sets import DiscoveredPaper, require_papers
from paper_reader.llm import DeepSeekClient, load_rendered_prompt
from paper_reader.paths import get_knowledge_root, get_runs_output_root, get_task_configs_root
from paper_reader.pdf_extract import ExtractionMode, PageNotFoundError, PdfExtractionError, extract_pages
from paper_reader.renderers import write_institutions_workbook

ConfidenceLevel = Literal["high", "medium", "low"]
ReviewStatus = Literal["ok", "needs_review", "error"]


class InstitutionTaskError(Exception):
    """Base exception for the institution task."""


class InstitutionTaskConfigError(InstitutionTaskError):
    """Raised when the institution task config is invalid."""


class InstitutionKnowledgeError(InstitutionTaskError):
    """Raised when institution knowledge files are invalid."""


class InstitutionExtraction(BaseModel):
    """Raw structured output produced by the model."""

    paper_title: str = ""
    author_names: list[str] = Field(default_factory=list)
    institution_candidates: list[str] = Field(default_factory=list)
    primary_institution_raw: str = ""
    primary_institution_reason: str = ""
    corresponding_author: str = ""
    confidence: ConfidenceLevel = "low"
    evidence_pages: list[int] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)
    notes: str = ""


@dataclass(frozen=True)
class MatchResult:
    value: str
    reason: str


@dataclass(frozen=True)
class InstitutionRecord:
    file_name: str
    paper_title: str
    primary_institution: str
    primary_institution_reason: str
    corresponding_author: str
    notable_lab: str
    notable_lab_reason: str
    notable_expert: str
    notable_expert_reason: str
    confidence: str
    evidence_pages: list[int]
    review_status: ReviewStatus
    notes: str


@dataclass(frozen=True)
class InstitutionRunReport:
    task: str
    input_set: str
    prompt_version: str
    output_dir: Path
    xlsx_path: Path
    json_dir: Path
    review_queue_path: Path
    run_state_path: Path
    processed_count: int
    ok_count: int
    needs_review_count: int
    error_count: int


@dataclass(frozen=True)
class PageStrategy:
    initial_pages: list[int]
    fallback_pages: list[int]
    fail_if_missing_fields: list[str]


@dataclass(frozen=True)
class InstitutionTaskConfig:
    task_name: str
    output: str
    parser_backend: str
    page_strategy: PageStrategy
    prompt_version: str


@dataclass(frozen=True)
class NotableLabDefinition:
    name: str
    aliases: list[str]
    institutions: list[str]


@dataclass(frozen=True)
class NotableExpertDefinition:
    name: str
    aliases: list[str]


@dataclass(frozen=True)
class InstitutionTaskAttempt:
    source_pages: list[int]
    context_text: str
    extraction: InstitutionExtraction


def run_institution_task(
    input_set: str,
    prompt_version: str | None = None,
    output_dir: Path | None = None,
    client: DeepSeekClient | None = None,
) -> InstitutionRunReport:
    config = load_institution_task_config()
    active_prompt_version = prompt_version or config.prompt_version
    papers = require_papers(input_set)
    run_dir = output_dir.resolve() if output_dir else _create_run_output_dir()
    json_dir = run_dir / "json"
    logs_dir = run_dir / "logs"
    xlsx_path = run_dir / "institutions.xlsx"
    review_queue_path = run_dir / "review_queue.jsonl"
    run_state_path = logs_dir / "run_state.jsonl"

    json_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    active_client = client or DeepSeekClient()
    alias_map = load_institution_aliases()
    notable_labs = load_notable_labs()
    notable_experts = load_notable_experts()

    records: list[InstitutionRecord] = []
    ok_count = 0
    needs_review_count = 0
    error_count = 0

    for paper in papers:
        try:
            attempts = _run_attempts_for_paper(
                paper=paper,
                prompt_version=active_prompt_version,
                config=config,
                client=active_client,
            )
            final_attempt = attempts[-1]
            record = _build_record(
                paper=paper,
                extraction=final_attempt.extraction,
                context_text=final_attempt.context_text,
                alias_map=alias_map,
                notable_labs=notable_labs,
                notable_experts=notable_experts,
            )
            sidecar_payload = _build_sidecar_payload(
                paper=paper,
                input_set=input_set,
                prompt_version=active_prompt_version,
                attempts=attempts,
                record=record,
            )
        except Exception as exc:
            record = InstitutionRecord(
                file_name=paper.relative_path.name,
                paper_title="",
                primary_institution="",
                primary_institution_reason="",
                corresponding_author="",
                notable_lab="",
                notable_lab_reason="",
                notable_expert="",
                notable_expert_reason="",
                confidence="",
                evidence_pages=[],
                review_status="error",
                notes=str(exc),
            )
            sidecar_payload = {
                "task": "institution",
                "input_set": input_set,
                "prompt_version": active_prompt_version,
                "paper_relative_path": paper.relative_path.as_posix(),
                "attempts": [],
                "record": _record_to_payload(record),
                "error": str(exc),
            }

        records.append(record)
        json_path = json_dir / _sidecar_name_for_paper(paper)
        _write_json(json_path, sidecar_payload)
        _append_jsonl(
            run_state_path,
            {
                "paper": paper.relative_path.as_posix(),
                "task": "institution",
                "status": _run_state_status(record.review_status),
                "json_path": json_path.as_posix(),
            },
        )
        if record.review_status in {"needs_review", "error"}:
            _append_jsonl(
                review_queue_path,
                {
                    "paper": paper.relative_path.as_posix(),
                    "task": "institution",
                    "review_status": record.review_status,
                    "json_path": json_path.as_posix(),
                    "reason": record.notes or record.review_status,
                },
            )

        if record.review_status == "ok":
            ok_count += 1
        elif record.review_status == "needs_review":
            needs_review_count += 1
        else:
            error_count += 1

    write_institutions_workbook(records, xlsx_path)
    return InstitutionRunReport(
        task="institution",
        input_set=input_set,
        prompt_version=active_prompt_version,
        output_dir=run_dir,
        xlsx_path=xlsx_path,
        json_dir=json_dir,
        review_queue_path=review_queue_path,
        run_state_path=run_state_path,
        processed_count=len(records),
        ok_count=ok_count,
        needs_review_count=needs_review_count,
        error_count=error_count,
    )


def normalize_institution(name: str, alias_map: dict[str, str] | None = None) -> str:
    stripped = name.strip()
    if not stripped:
        return ""

    active_alias_map = alias_map or load_institution_aliases()
    return active_alias_map.get(_normalize_text_key(stripped), stripped)


def match_notable_lab(
    primary_institution: str,
    page_text: str,
    notable_labs: list[NotableLabDefinition] | None = None,
) -> MatchResult | None:
    normalized_institution = normalize_institution(primary_institution)
    text_key = _normalize_text_key(page_text)

    for lab in notable_labs or load_notable_labs():
        for alias in [lab.name, *lab.aliases]:
            if _normalize_text_key(alias) in text_key:
                return MatchResult(
                    value=lab.name,
                    reason=f"Matched lab alias '{alias}' in extracted page text.",
                )

        if normalized_institution and normalized_institution in lab.institutions:
            return MatchResult(
                value=lab.name,
                reason=(
                    f"Normalized institution '{normalized_institution}' maps to notable lab '{lab.name}'."
                ),
            )

    return None


def match_notable_expert(
    corresponding_author: str,
    author_names: list[str],
    notable_experts: list[NotableExpertDefinition] | None = None,
) -> MatchResult | None:
    normalized_candidates = {
        _normalize_person_name(name): name
        for name in [corresponding_author, *author_names]
        if name.strip()
    }

    for expert in notable_experts or load_notable_experts():
        for alias in [expert.name, *expert.aliases]:
            normalized_alias = _normalize_person_name(alias)
            if normalized_alias in normalized_candidates:
                matched_name = normalized_candidates[normalized_alias]
                return MatchResult(
                    value=expert.name,
                    reason=f"Matched author '{matched_name}' against notable expert alias '{alias}'.",
                )

    return None


def load_institution_task_config() -> InstitutionTaskConfig:
    config_path = get_task_configs_root() / "institution.yaml"
    if not config_path.exists():
        raise InstitutionTaskConfigError(f"Institution task config not found: {config_path}")

    payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    page_strategy = payload.get("page_strategy") or {}
    try:
        return InstitutionTaskConfig(
            task_name=str(payload["task_name"]),
            output=str(payload["output"]),
            parser_backend=str(payload["parser_backend"]),
            page_strategy=PageStrategy(
                initial_pages=[int(page) for page in page_strategy["initial_pages"]],
                fallback_pages=[int(page) for page in page_strategy["fallback_pages"]],
                fail_if_missing_fields=[
                    str(field) for field in page_strategy["fail_if_missing_fields"]
                ],
            ),
            prompt_version=str(payload["prompt_version"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InstitutionTaskConfigError(
            f"Institution task config is invalid: {config_path}"
        ) from exc


def load_institution_aliases() -> dict[str, str]:
    payload = _load_yaml(get_knowledge_root() / "institution_aliases.yaml")
    alias_entries = payload.get("aliases")
    if not isinstance(alias_entries, dict):
        raise InstitutionKnowledgeError("institution_aliases.yaml must define an 'aliases' mapping.")

    alias_map: dict[str, str] = {}
    for canonical_name, aliases in alias_entries.items():
        if not isinstance(canonical_name, str) or not canonical_name.strip():
            raise InstitutionKnowledgeError("Canonical institution names must be non-empty strings.")
        if not isinstance(aliases, list):
            raise InstitutionKnowledgeError("Institution aliases must be lists.")

        canonical = canonical_name.strip()
        alias_map[_normalize_text_key(canonical)] = canonical
        for alias in aliases:
            if not isinstance(alias, str) or not alias.strip():
                raise InstitutionKnowledgeError("Institution aliases must be non-empty strings.")
            alias_map[_normalize_text_key(alias)] = canonical

    return alias_map


def load_notable_labs() -> list[NotableLabDefinition]:
    payload = _load_yaml(get_knowledge_root() / "notable_labs.yaml")
    entries = payload.get("labs")
    if not isinstance(entries, list):
        raise InstitutionKnowledgeError("notable_labs.yaml must define a 'labs' list.")

    labs: list[NotableLabDefinition] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise InstitutionKnowledgeError("Each notable lab entry must be an object.")
        try:
            labs.append(
                NotableLabDefinition(
                    name=str(entry["name"]).strip(),
                    aliases=[str(alias).strip() for alias in entry.get("aliases", [])],
                    institutions=[
                        normalize_institution(str(item).strip())
                        for item in entry.get("institutions", [])
                        if str(item).strip()
                    ],
                )
            )
        except KeyError as exc:
            raise InstitutionKnowledgeError("Each notable lab entry requires a name.") from exc
    return labs


def load_notable_experts() -> list[NotableExpertDefinition]:
    payload = _load_yaml(get_knowledge_root() / "notable_experts.yaml")
    entries = payload.get("experts")
    if not isinstance(entries, list):
        raise InstitutionKnowledgeError("notable_experts.yaml must define an 'experts' list.")

    experts: list[NotableExpertDefinition] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise InstitutionKnowledgeError("Each notable expert entry must be an object.")
        try:
            experts.append(
                NotableExpertDefinition(
                    name=str(entry["name"]).strip(),
                    aliases=[str(alias).strip() for alias in entry.get("aliases", [])],
                )
            )
        except KeyError as exc:
            raise InstitutionKnowledgeError("Each notable expert entry requires a name.") from exc
    return experts


def _run_attempts_for_paper(
    *,
    paper: DiscoveredPaper,
    prompt_version: str,
    config: InstitutionTaskConfig,
    client: DeepSeekClient,
) -> list[InstitutionTaskAttempt]:
    attempts: list[InstitutionTaskAttempt] = []

    initial_attempt = _run_single_attempt(
        paper=paper,
        source_pages=config.page_strategy.initial_pages,
        prompt_version=prompt_version,
        client=client,
    )
    attempts.append(initial_attempt)

    if not _needs_fallback(initial_attempt.extraction, config):
        return attempts

    fallback_source_pages = _merge_pages(
        config.page_strategy.initial_pages,
        config.page_strategy.fallback_pages,
    )
    try:
        fallback_attempt = _run_single_attempt(
            paper=paper,
            source_pages=fallback_source_pages,
            prompt_version=prompt_version,
            client=client,
        )
    except (PageNotFoundError, PdfExtractionError):
        return attempts

    attempts.append(fallback_attempt)
    return attempts


def _run_single_attempt(
    *,
    paper: DiscoveredPaper,
    source_pages: list[int],
    prompt_version: str,
    client: DeepSeekClient,
) -> InstitutionTaskAttempt:
    page_results = extract_pages(paper, source_pages, ExtractionMode.TEXT)
    public_pages = [page_index + 1 for page_index in source_pages]
    context_text = _build_context_text(page_results)
    rendered_prompt = load_rendered_prompt(
        task="institution",
        version=prompt_version,
        sample_id=paper.relative_path.as_posix(),
        input_payload={
            "paper_id": paper.relative_path.as_posix(),
            "context": context_text,
            "source_pages": public_pages,
        },
    )
    extraction = client.generate_json(
        system_prompt=rendered_prompt.system_prompt,
        user_prompt=rendered_prompt.user_prompt,
        response_model=InstitutionExtraction,
    )
    normalized_extraction = extraction.model_copy(
        update={
            "evidence_pages": _coerce_evidence_pages(
                extraction.evidence_pages,
                public_pages,
            )
        }
    )
    return InstitutionTaskAttempt(
        source_pages=public_pages,
        context_text=context_text,
        extraction=normalized_extraction,
    )


def _build_record(
    *,
    paper: DiscoveredPaper,
    extraction: InstitutionExtraction,
    context_text: str,
    alias_map: dict[str, str],
    notable_labs: list[NotableLabDefinition],
    notable_experts: list[NotableExpertDefinition],
) -> InstitutionRecord:
    primary_institution = normalize_institution(extraction.primary_institution_raw, alias_map)
    notable_lab = match_notable_lab(primary_institution, context_text, notable_labs)
    notable_expert = match_notable_expert(
        extraction.corresponding_author,
        extraction.author_names,
        notable_experts,
    )
    review_status = _determine_review_status(extraction, primary_institution)

    notes = extraction.notes.strip()
    if review_status == "needs_review":
        review_reason = _needs_review_reason(extraction, primary_institution)
        notes = review_reason if not notes else f"{notes} | {review_reason}"

    return InstitutionRecord(
        file_name=paper.relative_path.name,
        paper_title=extraction.paper_title.strip(),
        primary_institution=primary_institution,
        primary_institution_reason=extraction.primary_institution_reason.strip(),
        corresponding_author=extraction.corresponding_author.strip(),
        notable_lab=notable_lab.value if notable_lab else "",
        notable_lab_reason=notable_lab.reason if notable_lab else "",
        notable_expert=notable_expert.value if notable_expert else "",
        notable_expert_reason=notable_expert.reason if notable_expert else "",
        confidence=extraction.confidence,
        evidence_pages=sorted(dict.fromkeys(extraction.evidence_pages)),
        review_status=review_status,
        notes=notes,
    )


def _needs_fallback(
    extraction: InstitutionExtraction,
    config: InstitutionTaskConfig,
) -> bool:
    missing_primary = (
        "primary_institution" in config.page_strategy.fail_if_missing_fields
        and not extraction.primary_institution_raw.strip()
    )
    return missing_primary or not extraction.evidence_pages or extraction.confidence == "low"


def _determine_review_status(
    extraction: InstitutionExtraction,
    primary_institution: str,
) -> ReviewStatus:
    if not primary_institution:
        return "needs_review"
    if extraction.confidence == "low":
        return "needs_review"
    return "ok"


def _needs_review_reason(
    extraction: InstitutionExtraction,
    primary_institution: str,
) -> str:
    reasons: list[str] = []
    if not primary_institution:
        reasons.append("primary institution is empty")
    if extraction.confidence == "low":
        reasons.append("confidence is low")
    return ", ".join(reasons) or "manual review requested"


def _build_context_text(page_results: list[Any]) -> str:
    chunks: list[str] = []
    for result in page_results:
        text = (result.text or "").strip()
        chunks.append(f"[Page {result.page_index + 1}]\n{text}")
    return "\n\n".join(chunks).strip()


def _coerce_evidence_pages(raw_pages: list[int], allowed_pages: list[int]) -> list[int]:
    allowed = set(allowed_pages)
    coerced: list[int] = []
    for raw_page in raw_pages:
        candidate = int(raw_page)
        if candidate in allowed:
            coerced.append(candidate)
            continue
        if candidate + 1 in allowed:
            coerced.append(candidate + 1)
    return sorted(dict.fromkeys(coerced))


def _sidecar_name_for_paper(paper: DiscoveredPaper) -> str:
    relative_key = paper.relative_path.with_suffix("").as_posix().replace("/", "__")
    return f"{relative_key}.institution.json"


def _build_sidecar_payload(
    *,
    paper: DiscoveredPaper,
    input_set: str,
    prompt_version: str,
    attempts: list[InstitutionTaskAttempt],
    record: InstitutionRecord,
) -> dict[str, Any]:
    return {
        "task": "institution",
        "input_set": input_set,
        "prompt_version": prompt_version,
        "paper_relative_path": paper.relative_path.as_posix(),
        "attempts": [
            {
                "source_pages": attempt.source_pages,
                "raw_extraction": attempt.extraction.model_dump(mode="json"),
            }
            for attempt in attempts
        ],
        "record": _record_to_payload(record),
    }


def _record_to_payload(record: InstitutionRecord) -> dict[str, Any]:
    return asdict(record)


def _merge_pages(initial_pages: list[int], fallback_pages: list[int]) -> list[int]:
    merged = list(initial_pages)
    for page in fallback_pages:
        if page not in merged:
            merged.append(page)
    return merged


def _run_state_status(review_status: ReviewStatus) -> str:
    if review_status == "ok":
        return "done"
    return review_status


def _create_run_output_dir() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_dir = get_runs_output_root() / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise InstitutionKnowledgeError(f"Knowledge file not found: {path}")

    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, dict):
        raise InstitutionKnowledgeError(f"Knowledge file must contain an object: {path}")
    return payload


def _normalize_text_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _normalize_person_name(value: str) -> str:
    normalized = _normalize_text_key(value)
    return normalized.replace(".", "")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file_obj:
        file_obj.write(json.dumps(payload, ensure_ascii=False) + "\n")

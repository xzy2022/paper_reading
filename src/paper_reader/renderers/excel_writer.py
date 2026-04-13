"""Excel renderers for task outputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook


INSTITUTION_COLUMNS = [
    "file_name",
    "paper_title",
    "primary_institution",
    "primary_institution_reason",
    "corresponding_author",
    "notable_lab",
    "notable_lab_reason",
    "notable_expert",
    "notable_expert_reason",
    "confidence",
    "evidence_pages",
    "review_status",
    "notes",
]


def write_institutions_workbook(records: list[Any], path: Path) -> Path:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "institutions"
    worksheet.append(INSTITUTION_COLUMNS)

    for record in records:
        worksheet.append(
            [
                _cell_value(record.file_name),
                _cell_value(record.paper_title),
                _cell_value(record.primary_institution),
                _cell_value(record.primary_institution_reason),
                _cell_value(record.corresponding_author),
                _cell_value(record.notable_lab),
                _cell_value(record.notable_lab_reason),
                _cell_value(record.notable_expert),
                _cell_value(record.notable_expert_reason),
                _cell_value(record.confidence),
                _cell_value(", ".join(str(page) for page in record.evidence_pages)),
                _cell_value(record.review_status),
                _cell_value(record.notes),
            ]
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def _cell_value(value: str) -> str | None:
    text = (value or "").strip()
    return text or None
